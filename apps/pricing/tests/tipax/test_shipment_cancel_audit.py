"""Tests of the audit log written when a cancel changes a row."""
from apps.core.models import AuditLog

from .test_shipment_cancel import ACTION, OK, CancelTestBase
from .test_shipment_cancel_api import CancelApiBase


class CancelAuditServiceTests(CancelTestBase):
    def test_log_has_the_actor_and_the_codes(self):
        self.registered()
        self.run_cancel(OK, actor=self.buyer)
        log = AuditLog.objects.get(action=ACTION)
        self.assertEqual(log.actor, self.buyer)
        self.assertEqual(log.metadata["tracking_code"], "T-1")
        self.assertEqual(
            log.metadata["secondary_trace_code"], self.code
        )
        self.assertEqual(log.metadata["invoice_id"], self.invoice.pk)

    def test_log_without_an_actor(self):
        self.registered()
        self.run_cancel(OK)
        log = AuditLog.objects.get(action=ACTION)
        self.assertIsNone(log.actor)
        self.assertEqual(log.metadata["tracking_code"], "T-1")

    def test_a_repeated_cancel_logs_once(self):
        self.registered()
        self.run_cancel(OK)
        self.run_cancel()
        self.assertEqual(AuditLog.objects.filter(action=ACTION).count(), 1)


class CancelAuditApiTests(CancelApiBase):
    def test_log_has_the_user_as_actor(self):
        self.registered()
        response = self.cancel_as(self.shipper, OK)
        self.assertEqual(response.status_code, 200)
        log = AuditLog.objects.get(action=ACTION)
        self.assertEqual(log.actor, self.shipper)
        self.assertEqual(log.metadata["tracking_code"], "T-1")
# END_OF_FILE