"""Tests of the platform cancel of online orders (service and API)."""
from unittest import mock

from django.urls import reverse
from rest_framework.exceptions import NotFound

from apps.access.factories import add_member, make_user
from apps.invoices.online import cancelling, gateway
from apps.invoices.online.errors import (
    PaymentUnavailable,
    RefundFailed,
    ShipmentStarted,
)
from apps.invoices.tests.api_base import client_for, make_staff
from apps.invoices.tests.test_online_cancel import Status
from apps.invoices.tests.test_online_cancel_api import (
    CANCEL_KEYS,
    CancelApiBase,
)
from apps.invoices.tests.test_online_store_cancel import StoreCancelBase

CANCEL = "platform.orders.order.cancel"
VIEW = "platform.orders.order.view"
OTHER = "platform.catalog.brand_request.review"


class PlatformBase(CancelApiBase, StoreCancelBase):
    def setUp(self):
        super().setUp()
        self.staff = make_staff([CANCEL])

    def platform_cancel(self, invoice, actor=None):
        return cancelling.cancel_platform_order(
            actor=actor or self.actor, invoice_id=invoice.pk
        )

    def url_for(self, invoice_id):
        return reverse("admin-online-order-cancel", args=[invoice_id])

    def go(self, invoice_id, user=None):
        client = client_for(user or self.staff)
        return client.post(self.url_for(invoice_id), {}, format="json")


class PlatformServiceTests(PlatformBase):
    def test_order_of_two_sellers_is_cancelled_as_a_whole(self):
        invoice, second, other = self.placed_two()
        with mock.patch.object(
            gateway.MockGateway, "refund", autospec=True, return_value="r"
        ) as refund:
            _result, refunded = self.platform_cancel(invoice)
        self.assertTrue(refunded)
        self.assertEqual(
            refund.call_args.args[1:], (280000, f"invoice-{invoice.pk}")
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 5)
        self.assertEqual(self.returns().count(), 2)

    def test_order_of_one_seller_is_cancelled(self):
        invoice = self.placed()
        _result, refunded = self.platform_cancel(invoice)
        self.assertTrue(refunded)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(self.left(), 10)

    def test_log_names_the_platform_and_no_store(self):
        invoice = self.placed()
        self.platform_cancel(invoice)
        log = self.cancel_logs().get()
        self.assertEqual(log.actor, self.actor)
        self.assertIsNone(log.store_id)
        self.assertEqual(log.target_id, str(invoice.pk))
        self.assertEqual(
            log.metadata,
            {
                "number": invoice.number,
                "total": 240000,
                "gateway": "mock",
                "amount": 240000,
                "refund_reference": f"mock-refund-invoice-{invoice.pk}",
                "by": "platform",
            },
        )

    def test_second_cancel_changes_nothing(self):
        invoice = self.placed()
        self.platform_cancel(invoice)
        again, refunded = self.platform_cancel(invoice)
        self.assertFalse(refunded)
        self.assertEqual(again.status, "void")
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.returns().count(), 1)
        self.assertEqual(self.cancel_logs().count(), 1)

    def test_unknown_order_is_a_404(self):
        invoice = self.placed()
        with self.assertRaises(NotFound):
            cancelling.cancel_platform_order(
                actor=self.actor, invoice_id=invoice.pk + 1000
            )
        self.assert_still_paid(invoice)

    def test_parcel_that_is_waiting_stops_the_cancel(self):
        invoice, second, other = self.placed_two()
        self.shipment(invoice, Status.PENDING)
        with self.assertRaises(ShipmentStarted):
            self.platform_cancel(invoice)
        self.assert_two_untouched(invoice, second, other)

    def test_gateway_off_is_a_503_and_nothing_changes(self):
        invoice, second, other = self.placed_two()
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            with self.assertRaises(PaymentUnavailable):
                self.platform_cancel(invoice)
        self.assert_two_untouched(invoice, second, other)

    def test_failed_refund_rolls_everything_back(self):
        invoice, second, other = self.placed_two()
        with mock.patch.object(
            gateway.MockGateway, "refund", side_effect=RefundFailed()
        ):
            with self.assertRaises(RefundFailed):
                self.platform_cancel(invoice)
        self.assert_two_untouched(invoice, second, other)


class PlatformApiTests(PlatformBase):
    def test_anonymous_gets_401(self):
        invoice = self.placed()
        url = self.url_for(invoice.pk)
        response = client_for().post(url, {}, format="json")
        self.assertEqual(response.status_code, 401)
        self.assert_still_paid(invoice)

    def test_other_methods_are_not_allowed(self):
        invoice = self.placed()
        client = client_for(self.staff)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                url = self.url_for(invoice.pk)
                response = getattr(client, method)(url)
                self.assertEqual(response.status_code, 405)
        self.assert_still_paid(invoice)

    def test_multipart_is_not_supported(self):
        invoice = self.placed()
        response = client_for(self.staff).post(
            self.url_for(invoice.pk), {"a": "x"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assert_still_paid(invoice)

    def test_users_without_the_permission_get_403(self):
        invoice = self.placed()
        member, _membership = add_member(self.store, [])
        users = {
            "plain": make_user(),
            "owner": self.owner,
            "member": member,
            "other_staff": make_staff([OTHER]),
            "viewer": make_staff([VIEW]),
        }
        for name, user in users.items():
            with self.subTest(user=name):
                response = self.go(invoice.pk, user=user)
                self.assertEqual(response.status_code, 403)
        self.assert_still_paid(invoice)

    def test_staff_cancels_an_order(self):
        invoice = self.placed()
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), CANCEL_KEYS)
        self.assertTrue(response.data["refunded"])
        self.assertEqual(response.data["status"], "void")
        self.assertEqual(self.left(), 10)

    def test_staff_cancels_an_order_of_two_sellers(self):
        invoice, second, other = self.placed_two()
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["total"], 280000)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.left(second, other), 5)

    def test_unknown_order_gets_404(self):
        invoice = self.placed()
        response = self.go(invoice.pk + 1000)
        self.assertEqual(response.status_code, 404)
        self.assert_still_paid(invoice)

    def test_started_parcel_gets_409(self):
        invoice = self.placed()
        self.shipment(invoice, Status.REGISTERED)
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.code(response), "shipment_started")
        self.assert_still_paid(invoice)