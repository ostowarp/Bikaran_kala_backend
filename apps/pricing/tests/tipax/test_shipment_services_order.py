"""More tests of the Tipax shipment service: order and per store."""

from apps.access.factories import make_store
from apps.pricing.models import TipaxShipment
from apps.pricing.shipping.tipax import shipment_services as services

from .test_shipment_services import ANSWER, ServiceTestBase, Status


class PendingFirstTests(ServiceTestBase):
    def test_pending_row_wins_over_the_other_checks(self):
        self.make_row(Status.PENDING, "old-1")
        self.change_invoice(delivery_city="Nowhere")
        with self.assertRaises(services.TipaxShipmentConflictError):
            self.go(ANSWER)
        self.assertEqual(self.transport.calls, [])
        self.assertEqual(TipaxShipment.objects.count(), 1)


class AttemptPerStoreTests(ServiceTestBase):
    def make_other_row(self, status, code, tracking=""):
        _, other = make_store()
        return TipaxShipment.objects.create(
            invoice=self.invoice,
            store=other,
            status=status,
            secondary_trace_code=code,
            tracking_code=tracking,
            origin_latitude="1.5",
            origin_longitude="2.5",
        )

    def test_failed_row_of_another_store_is_not_counted(self):
        self.make_other_row(Status.FAILED, "other-1")
        shipment = self.go(ANSWER)
        self.assertEqual(shipment.secondary_trace_code, self.first_code(1))
        self.assertEqual(shipment.store_id, self.store.pk)

    def test_registered_row_of_another_store_is_not_returned(self):
        other = self.make_other_row(Status.REGISTERED, "other-2", "T-2")
        shipment = self.go(ANSWER)
        self.assertNotEqual(shipment.pk, other.pk)
        self.assertEqual(shipment.tracking_code, "TRK-777")
        self.assertEqual(len(self.transport.calls), 2)