"""Tests of the Tipax shipment refresh API. The network is faked."""

from unittest import mock

from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import client_for
from apps.pricing.models import TipaxSettings, TipaxShipment
from apps.pricing.shipping.tipax import shipment_services as services

from .test_shipment_api import SHIPMENT_KEYS, ShipmentApiBase
from .test_shipment_refresh import ACTION, answer, record
from .test_shipment_services import Status, audit_count


class RefreshApiBase(ShipmentApiBase):
    def setUp(self):
        super().setUp()
        self.url = self.refresh_url(self.invoice.pk)
        self.code = self.first_code()

    def refresh_url(self, invoice_id):
        return reverse(
            "tipax-shipment-refresh",
            kwargs={"store_id": self.store.pk, "invoice_id": invoice_id},
        )

    def pending(self):
        return self.make_row(Status.PENDING, self.code)

    def refresh_as(self, user, *answers, data=None, url=None):
        client = self.make_client(*answers)
        with mock.patch.object(
            services, "TipaxClient", return_value=client
        ):
            return client_for(user).post(
                url or self.url,
                {} if data is None else data,
                format="json",
            )

    def assert_row_pending(self, row):
        row.refresh_from_db()
        self.assertEqual(row.status, Status.PENDING)
        self.assertEqual(row.tracking_code, "")
        self.assertEqual(audit_count(ACTION), 0)


class RefreshPermissionTests(RefreshApiBase):
    def test_anonymous_is_rejected(self):
        self.pending()
        response = APIClient().post(self.url, {}, format="json")
        self.assertIn(response.status_code, (401, 403))

    def test_outsider_gets_404(self):
        row = self.pending()
        response = self.refresh_as(self.outsider)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])
        self.assert_row_pending(row)

    def test_owner_of_another_store_gets_404(self):
        row = self.pending()
        response = self.refresh_as(self.other_owner)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])
        self.assert_row_pending(row)

    def test_member_with_other_permission_gets_403(self):
        row = self.pending()
        response = self.refresh_as(self.other_role)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.transport.calls, [])
        self.assert_row_pending(row)

    def test_viewer_cannot_refresh(self):
        row = self.pending()
        response = self.refresh_as(self.viewer)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.transport.calls, [])
        self.assert_row_pending(row)


class RefreshApiTests(RefreshApiBase):
    def test_pending_row_is_registered(self):
        row = self.pending()
        response = self.refresh_as(
            self.shipper, answer([record(self.code)])
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(set(data), SHIPMENT_KEYS)
        self.assertEqual(data["id"], row.pk)
        self.assertEqual(data["status"], "registered")
        self.assertEqual(data["tracking_code"], "TRK-5")
        self.assertEqual(data["correlation_id"], "")
        row.refresh_from_db()
        self.assertEqual(row.status, Status.REGISTERED)
        self.assertEqual(audit_count(ACTION), 1)

    def test_empty_answer_keeps_the_row_pending(self):
        row = self.pending()
        response = self.refresh_as(self.shipper, answer([]))
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["status"], "pending")
        self.assertEqual(data["tracking_code"], "")
        self.assert_row_pending(row)

    def test_registered_row_is_returned_without_a_call(self):
        self.make_row(Status.REGISTERED, self.code)
        response = self.refresh_as(self.shipper)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "registered")
        self.assertEqual(self.transport.calls, [])

    def test_failed_row_is_returned_without_a_call(self):
        self.make_row(Status.FAILED, self.code)
        response = self.refresh_as(self.shipper)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "failed")
        self.assertEqual(self.transport.calls, [])

    def test_no_row_gets_404(self):
        response = self.refresh_as(self.shipper)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 0)

    def test_unknown_invoice_gets_404(self):
        row = self.pending()
        url = self.refresh_url(self.invoice.pk + 9999)
        response = self.refresh_as(self.shipper, url=url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.transport.calls, [])
        self.assert_row_pending(row)


class RefreshApiErrorTests(RefreshApiBase):
    def test_a_body_is_rejected(self):
        row = self.pending()
        response = self.refresh_as(self.shipper, data={"a": 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.transport.calls, [])
        self.assert_row_pending(row)

    def test_multipart_gets_415(self):
        row = self.pending()
        response = client_for(self.shipper).post(
            self.url, {"a": "1"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assert_row_pending(row)

    def test_other_methods_get_405(self):
        self.pending()
        api = client_for(self.shipper)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(api, method)(self.url)
                self.assertEqual(response.status_code, 405)

    def test_network_failure_gets_503_and_keeps_the_row(self):
        row = self.pending()
        response = self.refresh_as(
            self.shipper, OSError("a"), OSError("b")
        )
        self.assertEqual(response.status_code, 503)
        self.assert_row_pending(row)

    def test_two_records_get_502_and_keep_the_row(self):
        row = self.pending()
        payload = [record(self.code, "A"), record(self.code, "B")]
        response = self.refresh_as(self.shipper, answer(payload))
        self.assertEqual(response.status_code, 502)
        self.assert_row_pending(row)

    def test_missing_settings_get_503(self):
        row = self.pending()
        TipaxSettings.objects.filter(pk=1).update(username="")
        response = client_for(self.shipper).post(
            self.url, {}, format="json"
        )
        self.assertEqual(response.status_code, 503)
        self.assert_row_pending(row)
# END_OF_FILE