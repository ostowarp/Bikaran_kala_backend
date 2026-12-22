"""Tests for cancel_shipment: cancel a registered Tipax shipment."""
from unittest import mock

from rest_framework.exceptions import NotFound

from apps.pricing.models import TipaxSettings, TipaxShipment
from apps.pricing.shipping.tipax import shipment_cancel as cancel
from apps.pricing.shipping.tipax import shipment_services as services
from apps.pricing.shipping.tipax.errors import (
    TipaxNetworkError,
    TipaxNotConfiguredError,
    TipaxRequestRejectedError,
)

from . import test_shipment_services as base
from .base import API_URL, body

Status = TipaxShipment.Status
CANCEL_URL = API_URL + "/api/OM/v4/Parcels/Cancel/"
ACTION = "pricing.tipax_shipment_cancelled"
OTHER_ACTIONS = (
    "pricing.tipax_shipment_registered",
    "pricing.tipax_shipment_failed",
    "pricing.tipax_shipment_refreshed",
)
OK = (200, b"ok")


class CancelTestBase(base.ServiceTestBase):
    def setUp(self):
        super().setUp()
        self.code = self.first_code()

    def registered(self, attempt=1):
        return self.make_row(Status.REGISTERED, self.first_code(attempt))

    def cancel_with(self, client, actor=None):
        return cancel.cancel_shipment(
            store=self.store,
            invoice=self.invoice,
            actor=actor,
            client=client,
        )

    def run_cancel(self, *answers, actor=None):
        client = self.make_client(*answers)
        return self.cancel_with(client, actor=actor)

    def assert_no_audit(self):
        self.assertEqual(base.audit_count(ACTION), 0)
        for action in OTHER_ACTIONS:
            self.assertEqual(base.audit_count(action), 0)

    def assert_untouched(self, row, status, before):
        row.refresh_from_db()
        self.assertEqual(row.status, status)
        self.assertEqual(row.updated_at, before)
        self.assert_no_audit()

    def assert_unchanged(self, error_class, *answers):
        row = self.registered()
        before = row.updated_at
        with self.assertRaises(error_class):
            self.run_cancel(*answers)
        self.assert_untouched(row, Status.REGISTERED, before)
        row.refresh_from_db()
        self.assertEqual(row.tracking_code, "T-1")


class CancelSuccessTests(CancelTestBase):
    def test_registered_row_becomes_cancelled(self):
        row = self.registered()
        before = row.updated_at
        result = self.run_cancel(OK)
        self.assertEqual(result.pk, row.pk)
        self.assertEqual(result.status, Status.CANCELLED)
        row.refresh_from_db()
        self.assertEqual(row.status, Status.CANCELLED)
        self.assertEqual(row.tracking_code, "T-1")
        self.assertGreater(row.updated_at, before)
        self.assertEqual(base.audit_count(ACTION), 1)
        for action in OTHER_ACTIONS:
            self.assertEqual(base.audit_count(action), 0)

    def test_the_call_to_tipax(self):
        self.registered()
        self.run_cancel(OK)
        self.assertEqual(len(self.transport.calls), 2)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "PUT")
        self.assertEqual(call["url"], CANCEL_URL + "T-1")
        self.assertIsNone(call["data"])

    def test_an_actor_is_accepted(self):
        self.registered()
        result = self.run_cancel(OK, actor=self.buyer)
        self.assertEqual(result.status, Status.CANCELLED)
        self.assertEqual(base.audit_count(ACTION), 1)

    def test_only_the_newest_row_is_cancelled(self):
        older = self.make_row(Status.CANCELLED, self.first_code(1))
        newer = self.registered(2)
        result = self.run_cancel(OK)
        self.assertEqual(result.pk, newer.pk)
        self.assertEqual(result.status, Status.CANCELLED)
        older.refresh_from_db()
        self.assertEqual(older.status, Status.CANCELLED)
        self.assertEqual(base.audit_count(ACTION), 1)

    def test_a_new_shipment_can_be_registered_after_a_cancel(self):
        old = self.registered()
        self.run_cancel(OK)
        self.go(base.ANSWER)
        new = TipaxShipment.objects.get(
            secondary_trace_code=self.first_code(2)
        )
        self.assertEqual(new.status, Status.REGISTERED)
        old.refresh_from_db()
        self.assertEqual(old.status, Status.CANCELLED)
        self.assertEqual(TipaxShipment.objects.count(), 2)

    def test_client_is_built_from_the_settings(self):
        self.registered()
        client = self.make_client(OK)
        with mock.patch.object(
            services, "TipaxClient", return_value=client
        ):
            result = cancel.cancel_shipment(
                store=self.store, invoice=self.invoice
            )
        self.assertEqual(result.status, Status.CANCELLED)


class CancelStateTests(CancelTestBase):
    def test_no_row_is_not_found(self):
        client = self.make_client()
        with self.assertRaises(NotFound):
            self.cancel_with(client)
        self.assertEqual(self.transport.calls, [])

    def test_cancelled_row_is_returned_without_a_call(self):
        row = self.make_row(Status.CANCELLED, self.code)
        before = row.updated_at
        result = self.run_cancel()
        self.assertEqual(result.pk, row.pk)
        self.assertEqual(result.status, Status.CANCELLED)
        self.assertEqual(self.transport.calls, [])
        self.assert_untouched(row, Status.CANCELLED, before)

    def test_pending_row_is_a_conflict(self):
        row = self.make_row(Status.PENDING, self.code)
        before = row.updated_at
        with self.assertRaises(services.TipaxShipmentConflictError):
            self.run_cancel()
        self.assertEqual(self.transport.calls, [])
        self.assert_untouched(row, Status.PENDING, before)

    def test_failed_row_is_a_conflict(self):
        row = self.make_row(Status.FAILED, self.code)
        before = row.updated_at
        with self.assertRaises(services.TipaxShipmentConflictError):
            self.run_cancel()
        self.assertEqual(self.transport.calls, [])
        self.assert_untouched(row, Status.FAILED, before)


class CancelFailureTests(CancelTestBase):
    def test_a_refused_cancel_leaves_the_row(self):
        self.assert_unchanged(
            TipaxRequestRejectedError, (404, body(["not found"]))
        )

    def test_a_bad_request_leaves_the_row(self):
        self.assert_unchanged(
            TipaxRequestRejectedError, (400, body(["bad"]))
        )

    def test_a_server_error_leaves_the_row(self):
        self.assert_unchanged(
            TipaxRequestRejectedError, (500, body(["boom"]))
        )
        self.assertEqual(len(self.transport.calls), 2)

    def test_a_lost_answer_leaves_the_row(self):
        self.assert_unchanged(TipaxNetworkError, OSError("down"))
        self.assertEqual(len(self.transport.calls), 2)

    def test_a_false_success_flag_leaves_the_row(self):
        payload = {"isSuccess": False, "message": "no"}
        self.assert_unchanged(
            TipaxRequestRejectedError, (200, body(payload))
        )

    def test_missing_settings_leave_the_row(self):
        row = self.registered()
        before = row.updated_at
        TipaxSettings.objects.filter(pk=1).update(username="")
        with self.assertRaises(TipaxNotConfiguredError):
            cancel.cancel_shipment(store=self.store, invoice=self.invoice)
        self.assert_untouched(row, Status.REGISTERED, before)
# END_OF_FILE