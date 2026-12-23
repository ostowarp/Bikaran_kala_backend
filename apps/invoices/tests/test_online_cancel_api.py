"""Tests of the online order cancel API (POST, signed-in buyer)."""
from unittest import mock

from django.urls import reverse

from apps.access.factories import make_user
from apps.invoices.online import gateway
from apps.invoices.online.errors import RefundFailed
from apps.invoices.tests.api_base import client_for
from apps.invoices.tests.test_online_cancel import CancelBase, Status
from apps.invoices.tests.test_online_preview_api import ApiBase

CANCEL_KEYS = {
    "id",
    "number",
    "status",
    "total",
    "refunded",
    "refunded_total",
}


class CancelApiBase(ApiBase, CancelBase):
    def url_for(self, invoice_id):
        return reverse("online-order-cancel", args=[invoice_id])

    def go(self, invoice_id, user=None):
        client = client_for(user or self.buyer)
        return client.post(self.url_for(invoice_id), {}, format="json")

    def code(self, response):
        return response.json()["error"]["code"]


class AccessTests(CancelApiBase):
    def test_anonymous_gets_401(self):
        invoice = self.placed()
        url = self.url_for(invoice.pk)
        response = client_for().post(url, {}, format="json")
        self.assertEqual(response.status_code, 401)
        self.assert_still_paid(invoice)

    def test_other_methods_are_not_allowed(self):
        invoice = self.placed()
        client = client_for(self.buyer)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                url = self.url_for(invoice.pk)
                response = getattr(client, method)(url)
                self.assertEqual(response.status_code, 405)
        self.assert_still_paid(invoice)

    def test_multipart_is_not_supported(self):
        invoice = self.placed()
        url = self.url_for(invoice.pk)
        response = client_for(self.buyer).post(
            url, {"a": "x"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assert_still_paid(invoice)

    def test_other_buyer_gets_404(self):
        invoice = self.placed()
        response = self.go(invoice.pk, user=make_user())
        self.assertEqual(response.status_code, 404)
        self.assert_still_paid(invoice)

    def test_unknown_order_gets_404(self):
        response = self.go(999999)
        self.assertEqual(response.status_code, 404)


class SuccessTests(CancelApiBase):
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
        self.assertEqual(self.returns().count(), 1)
        self.assertEqual(self.cancel_logs().count(), 1)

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


class FailureTests(CancelApiBase):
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