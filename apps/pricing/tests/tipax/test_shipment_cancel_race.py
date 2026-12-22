"""Cancel: the row changed while Tipax was being called, and the log."""
from apps.core.models import AuditLog
from apps.pricing.models import TipaxShipment

from .test_shipment_cancel import ACTION, OK, CancelTestBase, Status


class CancelRaceTests(CancelTestBase):
    def test_a_row_cancelled_meanwhile_is_not_logged_again(self):
        row = self.registered()
        client = self.make_client(OK)

        def hook(number):
            if number == 2:
                TipaxShipment.objects.filter(pk=row.pk).update(
                    status=Status.CANCELLED
                )

        self.transport.hook = hook
        result = self.cancel_with(client)
        self.assertEqual(result.status, Status.CANCELLED)
        self.assertEqual(len(self.transport.calls), 2)
        self.assertEqual(
            AuditLog.objects.filter(action=ACTION).count(), 0
        )

    def test_log_has_the_store(self):
        self.registered()
        self.run_cancel(OK)
        log = AuditLog.objects.get(action=ACTION)
        self.assertEqual(log.store_id, self.store.pk)
# END_OF_FILE