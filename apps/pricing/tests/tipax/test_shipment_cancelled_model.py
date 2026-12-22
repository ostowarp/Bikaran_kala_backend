"""Database rules of the cancelled status of TipaxShipment."""

from apps.pricing.models import TipaxShipment

from .test_shipment_model import ShipmentModelBase

Status = TipaxShipment.Status


class CancelledStatusTests(ShipmentModelBase):
    def test_cancelled_is_a_valid_status(self):
        row = self.make("c-1", status=Status.CANCELLED)
        row.refresh_from_db()
        self.assertEqual(row.status, "cancelled")
        self.assertEqual(Status.CANCELLED.value, "cancelled")

    def test_cancelled_row_may_keep_its_tracking_code(self):
        row = self.make(
            "c-1", status=Status.CANCELLED, tracking_code="T-1"
        )
        row.refresh_from_db()
        self.assertEqual(row.tracking_code, "T-1")

    def test_cancelled_rows_can_repeat(self):
        self.make("c-1", status=Status.CANCELLED, tracking_code="T-1")
        self.make("c-2", status=Status.CANCELLED, tracking_code="T-2")
        count = TipaxShipment.objects.filter(
            invoice=self.invoice, store=self.store
        ).count()
        self.assertEqual(count, 2)

    def test_pending_after_cancelled_is_allowed(self):
        self.make("c-1", status=Status.CANCELLED, tracking_code="T-1")
        row = self.make("c-2")
        self.assertEqual(row.status, Status.PENDING)

    def test_registered_after_cancelled_is_allowed(self):
        self.make("c-1", status=Status.CANCELLED, tracking_code="T-1")
        row = self.make(
            "c-2", status=Status.REGISTERED, tracking_code="T-2"
        )
        self.assertEqual(row.status, Status.REGISTERED)

    def test_cancelled_does_not_block_an_active_row(self):
        self.make("c-1")
        row = self.make("c-2", status=Status.CANCELLED)
        self.assertEqual(row.status, Status.CANCELLED)

    def test_two_active_rows_are_still_rejected(self):
        self.make("c-1", status=Status.CANCELLED, tracking_code="T-1")
        self.make("c-2")
        self.assert_rejected("c-3")
        self.assert_rejected(
            "c-4", status=Status.REGISTERED, tracking_code="T-4"
        )

    def test_unknown_status_is_still_rejected(self):
        self.assert_rejected("c-1", status="Cancelled")
        self.assert_rejected("c-2", status="canceled")
# END_OF_FILE