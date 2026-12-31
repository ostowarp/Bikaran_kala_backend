"""Tests of the online checkout preview API (POST, signed-in buyer)."""
from decimal import Decimal

from django.urls import reverse

from apps.access.factories import make_user
from apps.catalog.models import ProductVariant
from apps.inventory.models import StockItem
from apps.inventory.tests.stock.api_base import details
from apps.invoices.models import Invoice, InvoiceCounter
from apps.invoices.tests.api_base import client_for
from apps.invoices.tests.test_online_preview import ROW_WORD, PreviewBase
from apps.sellers.models import Seller, SellerStatus
from apps.stores.models import Store, StoreStatus

RECEIVER_KEYS = ("name", "phone", "province", "city", "address")
TOTALS = {
    "subtotal": 200000,
    "discount_total": 0,
    "coupon_discount_total": 0,
    "tax_total": 0,
    "shipping_total": 40000,
    "total": 240000,
}
LINE_KEYS = {
    "variant_id",
    "seller_store_id",
    "product_name",
    "variant_name",
    "seller_store_name",
    "quantity",
    "unit_price",
    "discount_amount",
    "coupon_discount_amount",
    "tax_percent",
    "tax_amount",
    "line_total",
}


class ApiBase(PreviewBase):
    def setUp(self):
        super().setUp()
        self.url = reverse("online-checkout-preview")

    def body(self, rows=None, **extra):
        rows = [self.item_row()] if rows is None else rows
        return {"receiver": dict(self.receiver), "lines": rows, **extra}

    def post(self, body=None, user=None):
        body = self.body() if body is None else body
        client = client_for(user or self.buyer)
        return client.post(self.url, body, format="json")

    def refused(self, body=None):
        """A 400 answer; returns its field errors."""
        response = self.post(body)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Invoice.objects.count(), 0)
        return details(response)

    def row_refused(self, rows, number=1):
        """Exactly one error, and it belongs to this row."""
        errors = self.refused(self.body(rows))
        self.assertEqual(list(errors), ["lines"])
        self.assertEqual(len(errors["lines"]), 1)
        text = str(errors["lines"][0])
        self.assertTrue(text.startswith(f"{ROW_WORD} {number}:"))


class AccessTests(ApiBase):
    def test_anonymous_gets_401(self):
        client = client_for()
        response = client.post(self.url, self.body(), format="json")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(Invoice.objects.count(), 0)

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


class InputTests(ApiBase):
    def test_price_and_unknown_fields_are_refused(self):
        for key in ("unit_price", "discount_amount", "warehouse_id", "x"):
            with self.subTest(key=key):
                row = self.item_row(**{key: 1})
                errors = self.refused(self.body([row]))
                self.assertIn("lines", errors)

    def test_unknown_top_field_is_refused(self):
        errors = self.refused(self.body(buyer_id=1))
        self.assertIn("buyer_id", errors)

    def test_unknown_receiver_field_is_refused(self):
        self.receiver["country"] = "Iran"
        self.assertIn("receiver", self.refused())

    def test_each_receiver_field_is_needed(self):
        for key in RECEIVER_KEYS:
            with self.subTest(key=key):
                body = self.body()
                del body["receiver"][key]
                self.assertIn("receiver", self.refused(body))

    def test_blank_receiver_field_is_refused(self):
        for key in RECEIVER_KEYS:
            with self.subTest(key=key):
                body = self.body()
                body["receiver"][key] = ""
                self.assertIn("receiver", self.refused(body))

    def test_postal_code_is_optional(self):
        body = self.body()
        del body["receiver"]["postal_code"]
        self.assertEqual(self.post(body).status_code, 200)

    def test_bad_phone_is_refused(self):
        self.receiver["phone"] = "123"
        self.assertIn("receiver", self.refused())

    def test_receiver_is_needed(self):
        body = self.body()
        del body["receiver"]
        self.assertIn("receiver", self.refused(body))

    def test_cart_is_needed(self):
        self.assertIn("lines", self.refused(self.body([])))
        body = self.body()
        del body["lines"]
        self.assertIn("lines", self.refused(body))

    def test_bad_quantity_is_refused(self):
        for value in (0, -1, "abc", True, None, [1]):
            with self.subTest(value=value):
                row = self.item_row(quantity=value)
                self.refused(self.body([row]))

    def test_bad_ids_are_refused(self):
        for key in ("variant_id", "seller_store_id"):
            for value in (0, "x", None, 2**63):
                with self.subTest(key=key, value=value):
                    row = self.item_row()
                    row[key] = value
                    errors = self.refused(self.body([row]))
                    self.assertIn("lines", errors)


class RefusalTests(ApiBase):
    def test_variant_that_is_off(self):
        ProductVariant.objects.filter(pk=self.variant.pk).update(
            is_active=False
        )
        self.row_refused([self.item_row()])

    def test_store_that_is_suspended(self):
        Store.objects.filter(pk=self.store.pk).update(
            status=StoreStatus.SUSPENDED
        )
        self.row_refused([self.item_row()])

    def test_seller_that_is_suspended(self):
        Seller.objects.filter(pk=self.store.seller_id).update(
            status=SellerStatus.SUSPENDED
        )
        self.row_refused([self.item_row()])

    def test_not_enough_stock(self):
        self.row_refused([self.item_row(quantity=11)])

    def test_the_second_row_is_the_bad_one(self):
        bad = self.item_row()
        bad["variant_id"] = 999999999
        self.row_refused([self.item_row(), bad], 2)


class SuccessTests(ApiBase):
    def test_answer_has_lines_and_totals(self):
        response = self.post(self.body([self.item_row(quantity=2)]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), {"lines", "totals"})
        self.assertEqual(data["totals"], TOTALS)
        line = data["lines"][0]
        self.assertEqual(set(line), LINE_KEYS)
        self.assertEqual(line["variant_id"], self.variant.pk)
        self.assertEqual(line["seller_store_id"], self.store.pk)
        self.assertEqual(line["unit_price"], 100000)
        self.assertEqual(line["discount_amount"], 0)
        self.assertEqual(line["line_total"], 200000)
        self.assertEqual(Decimal(str(line["quantity"])), 2)

    def test_two_sellers_have_two_packages(self):
        owner, other, other_wh = self.other_seller()
        second = self.offer(store=other, owner=owner, price="50000")
        self.put(second, 5, warehouse=other_wh, owner=other)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        data = self.post(self.body(rows)).json()
        prices = [line["unit_price"] for line in data["lines"]]
        self.assertEqual(prices, [100000, 50000])
        self.assertEqual(data["totals"]["shipping_total"], 80000)
        self.assertEqual(data["totals"]["total"], 280000)

    def test_any_signed_in_user_can_preview(self):
        response = self.post(user=make_user())
        self.assertEqual(response.status_code, 200)

    def test_nothing_is_saved(self):
        body = self.body([self.item_row(quantity=3)])
        first = self.post(body).json()
        second = self.post(body).json()
        self.assertEqual(first, second)
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)
        item = StockItem.objects.get(variant=self.variant)
        self.assertEqual(item.quantity, 10)