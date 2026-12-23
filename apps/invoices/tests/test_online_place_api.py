"""Tests of the online checkout place API (POST, signed-in buyer)."""
from unittest import mock

from django.urls import reverse

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.inventory.models import StockMovement
from apps.invoices.models import Invoice
from apps.invoices.online import gateway, placing
from apps.invoices.online.errors import PaymentFailed
from apps.invoices.tests.api_base import client_for
from apps.invoices.tests.test_online_place import PlaceBase
from apps.invoices.tests.test_online_preview_api import LINE_KEYS, ApiBase

PLACED_KEYS = {
    "id",
    "number",
    "status",
    "issued_at",
    "counterparty_name",
    "counterparty_phone",
    "delivery_province",
    "delivery_city",
    "delivery_address",
    "delivery_postal_code",
    "subtotal",
    "discount_total",
    "tax_total",
    "shipping_total",
    "total",
    "lines",
    "payment_reference",
}


class PlaceApiBase(ApiBase, PlaceBase):
    def setUp(self):
        super().setUp()
        self.url = reverse("online-checkout-place")

    def body(self, rows=None, total=240000, **extra):
        if rows is None:
            rows = [self.item_row(quantity=2)]
        return {
            "receiver": dict(self.receiver),
            "lines": rows,
            "expected_total": total,
            **extra,
        }

    def failed(self, status, code, body=None):
        """A refused order: the status, the code and nothing saved."""
        response = self.post(body)
        self.assertEqual(response.status_code, status)
        self.assertEqual(response.json()["error"]["code"], code)
        self.assert_nothing_saved()
        return response


class AccessTests(PlaceApiBase):
    def test_anonymous_gets_401(self):
        response = client_for().post(self.url, self.body(), format="json")
        self.assertEqual(response.status_code, 401)
        self.assert_nothing_saved()

    def test_other_methods_are_not_allowed(self):
        client = client_for(self.buyer)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(client, method)(self.url)
                self.assertEqual(response.status_code, 405)

    def test_multipart_is_not_supported(self):
        response = client_for(self.buyer).post(
            self.url, {"lines": "x"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)

    def test_any_signed_in_user_can_order(self):
        user = make_user()
        response = self.post(user=user)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Invoice.objects.get().buyer_id, user.pk)


class InputTests(PlaceApiBase):
    def test_expected_total_is_needed(self):
        body = self.body()
        del body["expected_total"]
        self.assertIn("expected_total", self.refused(body))

    def test_bad_expected_total_is_refused(self):
        for value in (-1, "abc", "", None, True, 1.5, [1], 2**63):
            with self.subTest(value=value):
                errors = self.refused(self.body(total=value))
                self.assertIn("expected_total", errors)

    def test_unknown_fields_are_refused(self):
        errors = self.refused(self.body(buyer_id=1))
        self.assertIn("buyer_id", errors)
        row = self.item_row(unit_price=1)
        self.assertIn("lines", self.refused(self.body([row])))

    def test_receiver_is_checked(self):
        self.receiver["phone"] = "123"
        self.assertIn("receiver", self.refused())
        self.assert_nothing_saved()


class SuccessTests(PlaceApiBase):
    def test_answer_is_the_saved_order(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        data = response.json()
        self.assertEqual(set(data), PLACED_KEYS)
        invoice = Invoice.objects.get()
        self.assertEqual(data["id"], invoice.pk)
        self.assertEqual(data["number"], invoice.number)
        self.assertEqual(data["status"], "issued")
        self.assertEqual(data["subtotal"], 200000)
        self.assertEqual(data["discount_total"], 0)
        self.assertEqual(data["tax_total"], 0)
        self.assertEqual(data["shipping_total"], 40000)
        self.assertEqual(data["total"], 240000)
        reference = f"mock-invoice-{invoice.pk}"
        self.assertEqual(data["payment_reference"], reference)

    def test_answer_has_the_receiver(self):
        data = self.post().json()
        self.assertEqual(data["counterparty_name"], self.receiver["name"])
        self.assertEqual(data["counterparty_phone"], self.receiver["phone"])
        self.assertEqual(data["delivery_province"], self.receiver["province"])
        self.assertEqual(data["delivery_city"], self.receiver["city"])
        self.assertEqual(data["delivery_address"], self.receiver["address"])
        postal = self.receiver["postal_code"]
        self.assertEqual(data["delivery_postal_code"], postal)

    def test_answer_has_the_lines(self):
        data = self.post().json()
        self.assertEqual(len(data["lines"]), 1)
        line = data["lines"][0]
        self.assertEqual(set(line), LINE_KEYS)
        self.assertEqual(line["variant_id"], self.variant.pk)
        self.assertEqual(line["seller_store_id"], self.store.pk)
        self.assertEqual(line["unit_price"], 100000)
        self.assertEqual(line["line_total"], 200000)

    def test_order_stock_and_log_are_saved(self):
        self.post()
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(self.left(), 8)
        self.assertEqual(StockMovement.objects.count(), 1)
        paid = AuditLog.objects.filter(action=placing.PAID)
        self.assertEqual(paid.count(), 1)

    def test_two_sellers_have_two_packages(self):
        second, other = self.second_seller()
        rows = [self.item_row(), self.item_row(second, other, 2)]
        response = self.post(self.body(rows, 280000))
        self.assertEqual(response.status_code, 201)
        data = response.json()
        prices = [line["unit_price"] for line in data["lines"]]
        self.assertEqual(prices, [100000, 50000])
        self.assertEqual(data["shipping_total"], 80000)
        self.assertEqual(data["total"], 280000)


class FailureTests(PlaceApiBase):
    def test_changed_total_is_409(self):
        self.failed(409, "price_changed", self.body(total=239999))

    def test_gateway_refusal_is_402(self):
        with mock.patch.object(
            gateway.MockGateway, "charge", side_effect=PaymentFailed()
        ):
            self.failed(402, "payment_failed")

    def test_gateway_that_is_off_is_503(self):
        for value in ("", "stripe"):
            with self.subTest(value=value):
                with self.settings(ONLINE_PAYMENT_GATEWAY=value):
                    self.failed(503, "payment_unavailable")

    def test_short_stock_is_400(self):
        self.row_refused([self.item_row(quantity=11)])
        self.assert_nothing_saved()

    def test_the_second_row_is_the_bad_one(self):
        bad = self.item_row()
        bad["variant_id"] = 999999999
        self.row_refused([self.item_row(), bad], 2)
        self.assert_nothing_saved()

    def test_stock_ledger_refusal_is_400(self):
        with self.break_stock():
            self.row_refused([self.item_row(quantity=2)])
        self.assert_nothing_saved()