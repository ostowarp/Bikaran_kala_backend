"""Tests of the seller cancel API of online orders (POST)."""
from unittest import mock

from django.urls import reverse

from apps.access.factories import add_member, make_user
from apps.invoices import rules
from apps.invoices.models import Invoice
from apps.invoices.online import gateway
from apps.invoices.online.errors import RefundFailed
from apps.invoices.tests.api_base import client_for
from apps.invoices.tests.test_online_cancel import Status
from apps.invoices.tests.test_online_cancel_api import (
    CANCEL_KEYS,
    CancelApiBase,
)
from apps.invoices.tests.test_online_store_cancel import StoreCancelBase

VOID = "sales.sale.void"


class StoreApiBase(CancelApiBase, StoreCancelBase):
    """A store with a seller who may cancel and a member who may not."""

    def setUp(self):
        super().setUp()
        self.manager, _member = add_member(self.store, [VOID])
        self.no_perm, _member = add_member(self.store, [])

    def url_for(self, invoice_id, store=None):
        store = store or self.store
        return reverse(
            "store-online-order-cancel", args=[store.pk, invoice_id]
        )

    def go(self, invoice_id, user=None, store=None):
        client = client_for(user or self.manager)
        url = self.url_for(invoice_id, store)
        return client.post(url, {}, format="json")

    def rival(self):
        """A member with the permission in another seller store."""
        _owner, other, _wh = self.other_seller()
        user, _member = add_member(other, [VOID])
        return user, other


class AccessTests(StoreApiBase):
    def test_anonymous_gets_401(self):
        invoice = self.placed()
        url = self.url_for(invoice.pk)
        response = client_for().post(url, {}, format="json")
        self.assertEqual(response.status_code, 401)
        self.assert_still_paid(invoice)

    def test_other_methods_are_not_allowed(self):
        invoice = self.placed()
        client = client_for(self.manager)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                url = self.url_for(invoice.pk)
                response = getattr(client, method)(url)
                self.assertEqual(response.status_code, 405)
        self.assert_still_paid(invoice)

    def test_multipart_is_not_supported(self):
        invoice = self.placed()
        url = self.url_for(invoice.pk)
        response = client_for(self.manager).post(
            url, {"a": "x"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assert_still_paid(invoice)

    def test_the_buyer_is_not_a_member_and_gets_404(self):
        invoice = self.placed()
        response = self.go(invoice.pk, user=self.buyer)
        self.assertEqual(response.status_code, 404)
        self.assert_still_paid(invoice)

    def test_stranger_gets_404(self):
        invoice = self.placed()
        response = self.go(invoice.pk, user=make_user())
        self.assertEqual(response.status_code, 404)
        self.assert_still_paid(invoice)

    def test_member_of_another_store_gets_404(self):
        invoice = self.placed()
        user, _other = self.rival()
        response = self.go(invoice.pk, user=user)
        self.assertEqual(response.status_code, 404)
        self.assert_still_paid(invoice)

    def test_member_without_the_permission_gets_403(self):
        invoice = self.placed()
        response = self.go(invoice.pk, user=self.no_perm)
        self.assertEqual(response.status_code, 403)
        self.assert_still_paid(invoice)

    def test_unknown_order_gets_404(self):
        response = self.go(999999)
        self.assertEqual(response.status_code, 404)

    def test_order_of_another_seller_gets_404(self):
        invoice = self.placed()
        user, other = self.rival()
        response = self.go(invoice.pk, user=user, store=other)
        self.assertEqual(response.status_code, 404)
        self.assert_still_paid(invoice)

    def test_order_that_is_not_online_gets_404(self):
        invoice = self.placed()
        # A valid sale invoice of the store: every check of the table
        # holds, so only the kind keeps the order out of this cancel.
        Invoice.objects.filter(pk=invoice.pk).update(
            kind=rules.KIND_SALE,
            issuer_type=rules.ISSUER_STORE,
            store=self.store,
            buyer=None,
            buyer_name="",
            buyer_phone="",
            shipping_method="",
            payment_method="",
            shipping_total=0,
            total=200000,
        )
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.left(), 8)
        self.assertEqual(self.returns().count(), 0)


class SuccessTests(StoreApiBase):
    def test_answer_is_the_void_order(self):
        invoice = self.placed()
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), CANCEL_KEYS)
        self.assertEqual(data["id"], invoice.pk)
        self.assertEqual(data["number"], invoice.number)
        self.assertEqual(data["status"], "void")
        self.assertEqual(data["total"], 240000)
        self.assertIs(data["refunded"], True)

    def test_stock_and_log_are_saved(self):
        invoice = self.placed()
        self.go(invoice.pk)
        self.assertEqual(self.left(), 10)
        move = self.returns().get()
        self.assertEqual(move.actor, self.manager)
        log = self.cancel_logs().get()
        self.assertEqual(log.actor, self.manager)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.metadata["by"], "store")

    def test_second_cancel_is_200_without_refund(self):
        invoice = self.placed()
        self.go(invoice.pk)
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "void")
        self.assertIs(data["refunded"], False)
        self.assertEqual(self.left(), 10)
        self.assertEqual(self.returns().count(), 1)
        self.assertEqual(self.cancel_logs().count(), 1)


class FailureTests(StoreApiBase):
    def test_two_sellers_are_409_for_both(self):
        invoice, second, other = self.placed_two()
        rival, _member = add_member(other, [VOID])
        for user, store in ((self.manager, self.store), (rival, other)):
            with self.subTest(store=store.pk):
                response = self.go(invoice.pk, user=user, store=store)
                self.assertEqual(response.status_code, 409)
                self.assertEqual(self.code(response), "multi_seller_order")
        self.assert_two_untouched(invoice, second, other)

    def test_waiting_parcel_is_409(self):
        invoice = self.placed()
        self.shipment(invoice, Status.PENDING)
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.code(response), "shipment_started")
        self.assert_still_paid(invoice)

    def test_registered_parcel_is_409(self):
        invoice = self.placed()
        self.shipment(invoice, Status.REGISTERED)
        response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.code(response), "shipment_started")
        self.assert_still_paid(invoice)

    def test_refund_refusal_is_502(self):
        invoice = self.placed()
        with mock.patch.object(
            gateway.MockGateway, "refund", side_effect=RefundFailed()
        ):
            response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 502)
        self.assertEqual(self.code(response), "refund_failed")
        self.assert_still_paid(invoice)

    def test_gateway_that_is_off_is_503(self):
        invoice = self.placed()
        with self.settings(ONLINE_PAYMENT_GATEWAY=""):
            response = self.go(invoice.pk)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.code(response), "payment_unavailable")
        self.assert_still_paid(invoice)