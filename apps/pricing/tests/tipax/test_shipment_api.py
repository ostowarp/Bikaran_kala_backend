"""Tests of the Tipax shipment API of a store. The network is faked."""

from unittest import mock

from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import client_for
from apps.core.models import AuditLog
from apps.invoices.rules import STATUS_VOID
from apps.pricing.models import TipaxSettings, TipaxShipment
from apps.pricing.shipping.tipax import shipment_services as services

from .test_shipment_services import (
    ANSWER,
    AUDIT_OK,
    OPTIONS,
    ServiceTestBase,
    Status,
)

SHIPMENT_KEYS = {
    "id",
    "invoice",
    "store",
    "status",
    "secondary_trace_code",
    "tracking_code",
    "correlation_id",
    "error_message",
    "origin_latitude",
    "origin_longitude",
    "created_at",
    "updated_at",
}


class ShipmentApiBase(ServiceTestBase):
    def setUp(self):
        super().setUp()
        self.url = self.url_for(self.invoice.pk)
        self.shipper, _ = add_member(self.store, ["orders.order.ship"])
        self.viewer, _ = add_member(self.store, ["orders.order.view"])
        self.other_role, _ = add_member(self.store, ["sales.sale.view"])
        self.outsider = make_user()
        self.other_owner, _ = make_store()

    def url_for(self, invoice_id):
        return reverse(
            "tipax-shipment",
            kwargs={"store_id": self.store.pk, "invoice_id": invoice_id},
        )

    def body(self, **changes):
        data = dict(OPTIONS)
        data.update(changes)
        return data

    def post_as(self, user, data=None, *answers):
        if data is None:
            data = self.body()
        client = self.make_client(*answers)
        with mock.patch.object(
            services, "TipaxClient", return_value=client
        ):
            return client_for(user).post(self.url, data, format="json")

    def get_as(self, user):
        return client_for(user).get(self.url)


class PostPermissionTests(ShipmentApiBase):
    def test_anonymous_is_rejected(self):
        response = APIClient().post(self.url, self.body(), format="json")
        self.assertIn(response.status_code, (401, 403))

    def test_outsider_gets_404(self):
        self.assertEqual(self.post_as(self.outsider).status_code, 404)

    def test_owner_of_another_store_gets_404(self):
        response = self.post_as(self.other_owner)
        self.assertEqual(response.status_code, 404)

    def test_member_with_other_permission_gets_403(self):
        response = self.post_as(self.other_role)
        self.assertEqual(response.status_code, 403)

    def test_viewer_cannot_register(self):
        self.assertEqual(self.post_as(self.viewer).status_code, 403)
        self.assertEqual(TipaxShipment.objects.count(), 0)

    def test_shipper_can_register(self):
        response = self.post_as(self.shipper, None, ANSWER)
        self.assertEqual(response.status_code, 200, response.data)

    def test_owner_can_register(self):
        response = self.post_as(self.buyer, None, ANSWER)
        self.assertEqual(response.status_code, 200, response.data)

    def test_unknown_invoice_gets_404(self):
        self.url = self.url_for(999999)
        self.assertEqual(self.post_as(self.shipper).status_code, 404)


class PostValidationTests(ShipmentApiBase):
    def assert_bad(self, data, code=400):
        response = self.post_as(self.shipper, data)
        self.assertEqual(response.status_code, code, response.data)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 0)

    def test_every_field_is_required(self):
        for name in OPTIONS:
            data = self.body()
            del data[name]
            self.assert_bad(data)

    def test_unknown_key_is_refused(self):
        self.assert_bad(self.body(extra=1))

    def test_text_in_a_number_field(self):
        self.assert_bad(self.body(service_id="abc"))

    def test_fraction_in_a_number_field(self):
        self.assert_bad(self.body(pack_type=1.5))

    def test_negative_number(self):
        self.assert_bad(self.body(payment_type=-1))

    def test_too_big_number(self):
        self.assert_bad(self.body(pickup_type=2147483648))

    def test_blank_latitude(self):
        self.assert_bad(self.body(origin_latitude=""))

    def test_wrong_latitude_is_refused_by_the_service(self):
        self.assert_bad(self.body(origin_latitude="95"))

    def test_void_invoice(self):
        self.change_invoice(status=STATUS_VOID)
        self.assert_bad(self.body())


class PostResultTests(ShipmentApiBase):
    def test_success_body(self):
        response = self.post_as(self.shipper, None, ANSWER)
        self.assertEqual(response.status_code, 200)
        data = response.data
        self.assertEqual(set(data), SHIPMENT_KEYS)
        self.assertEqual(data["status"], "registered")
        self.assertEqual(data["tracking_code"], "TRK-777")
        self.assertEqual(data["correlation_id"], "corr-9")
        self.assertEqual(data["invoice"], self.invoice.pk)
        self.assertEqual(data["store"], self.store.pk)
        self.assertEqual(data["origin_latitude"], "35.7")
        self.assertEqual(TipaxShipment.objects.count(), 1)

    def test_audit_actor_is_the_user(self):
        self.post_as(self.shipper, None, ANSWER)
        log = AuditLog.objects.get(action=AUDIT_OK)
        self.assertEqual(log.actor, self.shipper)

    def test_second_call_returns_the_same_row(self):
        first = self.post_as(self.shipper, None, ANSWER)
        second = self.post_as(self.shipper)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second.data["id"], first.data["id"])
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)

    def test_rejected_by_tipax(self):
        response = self.post_as(self.shipper, None, (400, b"{}"))
        self.assertEqual(response.status_code, 502)
        row = TipaxShipment.objects.get()
        self.assertEqual(row.status, Status.FAILED)

    def test_server_error_keeps_the_row_pending(self):
        response = self.post_as(self.shipper, None, (500, b"{}"))
        self.assertEqual(response.status_code, 502)
        row = TipaxShipment.objects.get()
        self.assertEqual(row.status, Status.PENDING)

    def test_network_error_keeps_the_row_pending(self):
        response = self.post_as(self.shipper, None, OSError("boom"))
        self.assertEqual(response.status_code, 503)
        row = TipaxShipment.objects.get()
        self.assertEqual(row.status, Status.PENDING)

    def test_pending_row_gives_409(self):
        self.make_row(Status.PENDING, "old-1")
        response = self.post_as(self.shipper, None, ANSWER)
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)

    def test_new_attempt_after_a_failed_row(self):
        self.make_row(Status.FAILED, self.first_code())
        response = self.post_as(self.shipper, None, ANSWER)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.data["secondary_trace_code"], self.first_code(2)
        )

    def test_not_configured_gives_503(self):
        TipaxSettings.objects.filter(pk=1).update(username="")
        response = client_for(self.shipper).post(
            self.url, self.body(), format="json"
        )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(TipaxShipment.objects.count(), 0)


class GetTests(ShipmentApiBase):
    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_outsider_gets_404(self):
        self.assertEqual(self.get_as(self.outsider).status_code, 404)

    def test_owner_of_another_store_gets_404(self):
        self.assertEqual(self.get_as(self.other_owner).status_code, 404)

    def test_member_with_other_permission_gets_403(self):
        self.assertEqual(self.get_as(self.other_role).status_code, 403)

    def test_no_row_gives_404(self):
        self.assertEqual(self.get_as(self.viewer).status_code, 404)

    def test_unknown_invoice_gives_404(self):
        self.url = self.url_for(999999)
        self.assertEqual(self.get_as(self.viewer).status_code, 404)

    def test_viewer_reads_the_row(self):
        row = self.make_row(Status.REGISTERED, "new-1")
        response = self.get_as(self.viewer)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), SHIPMENT_KEYS)
        self.assertEqual(response.data["id"], row.pk)
        self.assertEqual(response.data["tracking_code"], "T-1")

    def test_owner_reads_the_row(self):
        self.make_row(Status.PENDING, "new-1")
        response = self.get_as(self.buyer)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "pending")

    def test_latest_row_is_returned(self):
        self.make_row(Status.FAILED, "old-1")
        self.make_row(Status.REGISTERED, "new-2")
        response = self.get_as(self.viewer)
        self.assertEqual(response.data["secondary_trace_code"], "new-2")


class MethodTests(ShipmentApiBase):
    def test_patch_is_not_allowed(self):
        response = client_for(self.shipper).patch(
            self.url, self.body(), format="json"
        )
        self.assertEqual(response.status_code, 405)

    def test_delete_is_not_allowed(self):
        response = client_for(self.shipper).delete(self.url)
        self.assertEqual(response.status_code, 405)

    def test_multipart_is_refused(self):
        response = client_for(self.shipper).post(
            self.url, self.body(), format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assertEqual(TipaxShipment.objects.count(), 0)