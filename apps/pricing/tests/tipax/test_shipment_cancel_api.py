"""Tests of the Tipax shipment cancel API. The network is faked."""
from unittest import mock

from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import client_for
from apps.pricing.models import TipaxSettings, TipaxShipment
from apps.pricing.shipping.tipax import shipment_services as services

from .base import body
from .test_shipment_api import SHIPMENT_KEYS, ShipmentApiBase
from .test_shipment_cancel import ACTION
from .test_shipment_services import Status, audit_count

OK = (200, b"ok")


class CancelApiBase(ShipmentApiBase):
    def setUp(self):
        super().setUp()
        self.url = self.cancel_url(self.invoice.pk)
        self.code = self.first_code()

    def cancel_url(self, invoice_id):
        return reverse(
            "tipax-shipment-cancel",
            kwargs={"store_id": self.store.pk, "invoice_id": invoice_id},
        )

    def registered(self):
        return self.make_row(Status.REGISTERED, self.code)

    def cancel_as(self, user, *answers, data=None, url=None):
        client = self.make_client(*answers)
        with mock.patch.object(
            services, "TipaxClient", return_value=client
        ):
            return client_for(user).post(
                url or self.url,
                {} if data is None else data,
                format="json",
            )

    def assert_row(self, row, status):
        row.refresh_from_db()
        self.assertEqual(row.status, status)
        self.assertEqual(audit_count(ACTION), 0)


class CancelPermissionTests(CancelApiBase):
    def test_anonymous_is_rejected(self):
        self.registered()
        response = APIClient().post(self.url, {}, format="json")
        self.assertIn(response.status_code, (401, 403))

    def test_outsider_gets_404(self):
        row = self.registered()
        response = self.cancel_as(self.outsider)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.REGISTERED)

    def test_owner_of_another_store_gets_404(self):
        row = self.registered()
        response = self.cancel_as(self.other_owner)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.REGISTERED)

    def test_member_with_other_permission_gets_403(self):
        row = self.registered()
        response = self.cancel_as(self.other_role)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.REGISTERED)

    def test_viewer_cannot_cancel(self):
        row = self.registered()
        response = self.cancel_as(self.viewer)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.REGISTERED)

    def test_owner_can_cancel(self):
        self.registered()
        response = self.cancel_as(self.buyer, OK)
        self.assertEqual(response.status_code, 200, response.data)

    def test_unknown_invoice_gets_404(self):
        self.registered()
        url = self.cancel_url(999999)
        response = self.cancel_as(self.shipper, url=url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])


class CancelApiTests(CancelApiBase):
    def test_registered_row_is_cancelled(self):
        row = self.registered()
        response = self.cancel_as(self.shipper, OK)
        self.assertEqual(response.status_code, 200, response.data)
        data = response.json()
        self.assertEqual(set(data), SHIPMENT_KEYS)
        self.assertEqual(data["id"], row.pk)
        self.assertEqual(data["status"], "cancelled")
        self.assertEqual(data["tracking_code"], "T-1")
        row.refresh_from_db()
        self.assertEqual(row.status, Status.CANCELLED)
        self.assertEqual(audit_count(ACTION), 1)

    def test_cancelled_row_is_returned_without_a_call(self):
        self.make_row(Status.CANCELLED, self.code)
        response = self.cancel_as(self.shipper)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "cancelled")
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(audit_count(ACTION), 0)

    def test_no_row_gets_404(self):
        response = self.cancel_as(self.shipper)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])

    def test_pending_row_gets_409(self):
        row = self.make_row(Status.PENDING, self.code)
        response = self.cancel_as(self.shipper)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.PENDING)

    def test_failed_row_gets_409(self):
        row = self.make_row(Status.FAILED, self.code)
        response = self.cancel_as(self.shipper)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.FAILED)

    def test_a_refused_cancel_gets_502(self):
        row = self.registered()
        response = self.cancel_as(
            self.shipper, (404, body(["not found"]))
        )
        self.assertEqual(response.status_code, 502)
        self.assert_row(row, Status.REGISTERED)

    def test_a_server_error_gets_502(self):
        row = self.registered()
        response = self.cancel_as(self.shipper, (500, body(["boom"])))
        self.assertEqual(response.status_code, 502)
        self.assert_row(row, Status.REGISTERED)

    def test_a_false_success_flag_gets_502(self):
        row = self.registered()
        payload = {"isSuccess": False}
        response = self.cancel_as(self.shipper, (200, body(payload)))
        self.assertEqual(response.status_code, 502)
        self.assert_row(row, Status.REGISTERED)

    def test_a_network_failure_gets_503(self):
        row = self.registered()
        response = self.cancel_as(self.shipper, OSError("down"))
        self.assertEqual(response.status_code, 503)
        self.assertEqual(len(self.transport.calls), 2)
        self.assert_row(row, Status.REGISTERED)

    def test_missing_settings_get_503(self):
        row = self.registered()
        TipaxSettings.objects.filter(pk=1).update(username="")
        response = self.cancel_as(self.shipper)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.REGISTERED)


class CancelRequestShapeTests(CancelApiBase):
    def test_a_body_is_rejected(self):
        row = self.registered()
        response = self.cancel_as(self.shipper, OK, data={"a": 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.transport.calls, [])
        self.assert_row(row, Status.REGISTERED)

    def test_multipart_gets_415(self):
        row = self.registered()
        api = client_for(self.shipper)
        response = api.post(self.url, {"a": "1"}, format="multipart")
        self.assertEqual(response.status_code, 415)
        self.assert_row(row, Status.REGISTERED)

    def test_other_methods_are_not_allowed(self):
        row = self.registered()
        api = client_for(self.shipper)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(api, method)(self.url)
                self.assertEqual(response.status_code, 405)
        self.assert_row(row, Status.REGISTERED)
        self.assertEqual(TipaxShipment.objects.count(), 1)
# END_OF_FILE