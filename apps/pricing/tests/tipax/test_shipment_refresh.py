"""Tests for refresh_shipment: ask Tipax about a pending shipment."""

from unittest import mock

from django.db import connection
from rest_framework.exceptions import NotFound

from apps.pricing.models import TipaxShipment
from apps.pricing.shipping.tipax import shipment_refresh as refresh
from apps.pricing.shipping.tipax.errors import (
    TipaxBadResponseError,
    TipaxNetworkError,
    TipaxRequestRejectedError,
)

from . import test_shipment_services as base
from .base import API_URL, body

Status = TipaxShipment.Status
TRACK_URL = API_URL + "/api/OM/v4/Tracking/BySecondaryTraceCode/"
ACTION = "pricing.tipax_shipment_refreshed"
OTHER_ACTIONS = (
    "pricing.tipax_shipment_registered",
    "pricing.tipax_shipment_failed",
)


def record(code, tracking="TRK-5"):
    return {
        "secondaryTraceCode": code,
        "trackingCode": tracking,
        "statusId": 59,
    }


def answer(payload):
    return 200, body(payload)


class RefreshTestBase(base.ServiceTestBase):
    def setUp(self):
        super().setUp()
        self.code = self.first_code()

    def pending(self, attempt=1):
        return self.make_row(Status.PENDING, self.first_code(attempt))

    def refresh_with(self, client, actor=None):
        return refresh.refresh_shipment(
            store=self.store,
            invoice=self.invoice,
            actor=actor,
            client=client,
        )

    def run_refresh(self, *answers, actor=None):
        client = self.make_client(*answers)
        return self.refresh_with(client, actor=actor)

    def assert_no_audit(self):
        self.assertEqual(base.audit_count(ACTION), 0)
        for action in OTHER_ACTIONS:
            self.assertEqual(base.audit_count(action), 0)

    def assert_untouched(self, row, before):
        row.refresh_from_db()
        self.assertEqual(row.status, Status.PENDING)
        self.assertEqual(row.tracking_code, "")
        self.assertEqual(row.error_message, "")
        self.assertEqual(row.updated_at, before)
        self.assert_no_audit()


class RegisterByTrackingTests(RefreshTestBase):
    def test_pending_row_becomes_registered(self):
        row = self.pending()
        before = row.updated_at
        result = self.run_refresh(answer([record(self.code)]))
        self.assertEqual(result.pk, row.pk)
        self.assertEqual(result.status, Status.REGISTERED)
        self.assertEqual(result.tracking_code, "TRK-5")
        row.refresh_from_db()
        self.assertEqual(row.status, Status.REGISTERED)
        self.assertEqual(row.tracking_code, "TRK-5")
        self.assertEqual(row.correlation_id, "")
        self.assertEqual(row.error_message, "")
        self.assertGreater(row.updated_at, before)
        self.assertEqual(base.audit_count(ACTION), 1)
        for action in OTHER_ACTIONS:
            self.assertEqual(base.audit_count(action), 0)
        self.assertEqual(len(self.transport.calls), 2)
        call = self.transport.calls[1]
        self.assertEqual(call["method"], "POST")
        self.assertEqual(call["url"], TRACK_URL + self.code)
        self.assertIsNone(call["data"])

    def test_a_single_record_is_accepted(self):
        self.pending()
        result = self.run_refresh(answer(record(self.code)))
        self.assertEqual(result.status, Status.REGISTERED)
        self.assertEqual(result.tracking_code, "TRK-5")

    def test_an_actor_is_accepted(self):
        self.pending()
        result = self.run_refresh(
            answer([record(self.code)]), actor=self.buyer
        )
        self.assertEqual(result.status, Status.REGISTERED)
        self.assertEqual(base.audit_count(ACTION), 1)

    def test_records_of_other_parcels_are_ignored(self):
        self.pending()
        payload = [record("bk-other", "X"), record(self.code), "junk"]
        result = self.run_refresh(answer(payload))
        self.assertEqual(result.tracking_code, "TRK-5")

    def test_tracking_code_is_trimmed(self):
        self.pending()
        payload = [record(self.code, "  TRK-5 ")]
        result = self.run_refresh(answer(payload))
        self.assertEqual(result.tracking_code, "TRK-5")

    def test_longest_tracking_code_is_accepted(self):
        self.pending()
        payload = [record(self.code, "T" * 64)]
        result = self.run_refresh(answer(payload))
        self.assertEqual(result.tracking_code, "T" * 64)

    def test_newest_row_is_the_one_checked(self):
        old = self.make_row(Status.FAILED, self.first_code(1))
        row = self.pending(2)
        code = self.first_code(2)
        result = self.run_refresh(answer([record(code)]))
        self.assertEqual(result.pk, row.pk)
        self.assertEqual(result.status, Status.REGISTERED)
        self.assertEqual(
            self.transport.calls[1]["url"], TRACK_URL + code
        )
        old.refresh_from_db()
        self.assertEqual(old.status, Status.FAILED)


class StayPendingTests(RefreshTestBase):
    def bad_records(self):
        yield {"secondaryTraceCode": self.code}
        values = (None, "", "   ", 7, True, ["x"], "T" * 65)
        for value in values:
            yield record(self.code, value)

    def test_no_record_keeps_the_row_pending(self):
        row = self.pending()
        before = row.updated_at
        payloads = (
            [],
            [record(self.code.upper())],
            [record(self.code + "0")],
            [record("bk-other")],
            ["x", 7, None],
        )
        for payload in payloads:
            with self.subTest(payload=payload):
                result = self.run_refresh(answer(payload))
                self.assertEqual(result.status, Status.PENDING)
                self.assert_untouched(row, before)

    def test_wrong_shape_raises_and_keeps_the_row(self):
        row = self.pending()
        before = row.updated_at
        steps = (
            (200, b""),
            answer("text"),
            answer(7),
            answer(None),
            answer(True),
        )
        for step in steps:
            with self.subTest(step=step):
                with self.assertRaises(TipaxBadResponseError):
                    self.run_refresh(step)
                self.assert_untouched(row, before)

    def test_two_records_with_our_code_raise(self):
        row = self.pending()
        before = row.updated_at
        payload = [record(self.code, "A"), record(self.code, "B")]
        with self.assertRaises(TipaxBadResponseError):
            self.run_refresh(answer(payload))
        self.assert_untouched(row, before)

    def test_a_bad_tracking_code_raises(self):
        row = self.pending()
        before = row.updated_at
        for index, item in enumerate(self.bad_records()):
            with self.subTest(index=index):
                with self.assertRaises(TipaxBadResponseError):
                    self.run_refresh(answer([item]))
                self.assert_untouched(row, before)

    def test_network_failure_keeps_the_row(self):
        row = self.pending()
        before = row.updated_at
        with self.assertRaises(TipaxNetworkError):
            self.run_refresh(OSError("a"), OSError("b"))
        self.assert_untouched(row, before)

    def test_a_rejected_call_never_fails_the_row(self):
        row = self.pending()
        before = row.updated_at
        for status in (400, 404, 500):
            with self.subTest(status=status):
                with self.assertRaises(TipaxRequestRejectedError):
                    self.run_refresh((status, body(["no"])))
                self.assert_untouched(row, before)


class OtherRowsTests(RefreshTestBase):
    def test_registered_row_is_returned_without_a_call(self):
        row = self.make_row(Status.REGISTERED, self.code)
        result = self.run_refresh()
        self.assertEqual(result.pk, row.pk)
        self.assertEqual(result.status, Status.REGISTERED)
        self.assertEqual(result.tracking_code, "T-1")
        self.assertEqual(self.transport.calls, [])
        self.assert_no_audit()

    def test_failed_row_is_returned_without_a_call(self):
        row = self.make_row(Status.FAILED, self.code)
        result = self.run_refresh()
        self.assertEqual(result.pk, row.pk)
        self.assertEqual(result.status, Status.FAILED)
        self.assertEqual(self.transport.calls, [])
        self.assert_no_audit()

    def test_no_row_is_not_found(self):
        with self.assertRaises(NotFound):
            self.run_refresh()
        self.assertEqual(self.transport.calls, [])


class ClientAndTransactionTests(RefreshTestBase):
    def test_client_is_built_when_missing(self):
        self.pending()
        client = self.make_client(answer([record(self.code)]))
        with mock.patch.object(
            refresh, "_make_client", return_value=client
        ) as made:
            result = refresh.refresh_shipment(
                store=self.store, invoice=self.invoice
            )
        made.assert_called_once_with()
        self.assertEqual(result.status, Status.REGISTERED)

    def test_client_is_not_built_for_a_finished_row(self):
        self.make_row(Status.REGISTERED, self.code)
        with mock.patch.object(refresh, "_make_client") as made:
            refresh.refresh_shipment(
                store=self.store, invoice=self.invoice
            )
        made.assert_not_called()

    def test_client_is_not_built_without_a_row(self):
        with mock.patch.object(refresh, "_make_client") as made:
            with self.assertRaises(NotFound):
                refresh.refresh_shipment(
                    store=self.store, invoice=self.invoice
                )
        made.assert_not_called()

    def test_network_call_is_outside_a_transaction(self):
        self.pending()
        baseline = len(connection.savepoint_ids)
        self.run_refresh(answer([record(self.code)]))
        self.assertEqual(self.transport.depths, [baseline, baseline])

    def test_row_changed_meanwhile_is_not_logged_again(self):
        row = self.pending()
        client = self.make_client(answer([record(self.code)]))

        def hook(number):
            if number == 2:
                TipaxShipment.objects.filter(pk=row.pk).update(
                    status=Status.REGISTERED, tracking_code="OTHER"
                )

        self.transport.hook = hook
        result = self.refresh_with(client)
        self.assertEqual(result.status, Status.REGISTERED)
        self.assertEqual(result.tracking_code, "OTHER")
        self.assertEqual(base.audit_count(ACTION), 0)
# END_OF_FILE