"""Tests of the audit log written when a refresh registers a row."""

from apps.core.models import AuditLog

from .test_shipment_refresh import ACTION, RefreshTestBase, answer, record
from .test_shipment_refresh_api import RefreshApiBase


class AuditServiceTests(RefreshTestBase):
    def test_log_has_the_actor_and_the_codes(self):
        self.pending()
        self.run_refresh(answer([record(self.code)]), actor=self.buyer)
        log = AuditLog.objects.get(action=ACTION)
        self.assertEqual(log.actor, self.buyer)
        self.assertEqual(log.metadata["tracking_code"], "TRK-5")
        self.assertEqual(
            log.metadata["secondary_trace_code"], self.code
        )
        self.assertEqual(log.metadata["invoice_id"], self.invoice.pk)

    def test_log_without_an_actor(self):
        self.pending()
        self.run_refresh(answer([record(self.code)]))
        log = AuditLog.objects.get(action=ACTION)
        self.assertIsNone(log.actor)
        self.assertEqual(log.metadata["tracking_code"], "TRK-5")


class AuditApiTests(RefreshApiBase):
    def test_log_has_the_user_as_actor(self):
        self.pending()
        response = self.refresh_as(
            self.shipper, answer([record(self.code)])
        )
        self.assertEqual(response.status_code, 200)
        log = AuditLog.objects.get(action=ACTION)
        self.assertEqual(log.actor, self.shipper)
        self.assertEqual(log.metadata["tracking_code"], "TRK-5")
# END_OF_FILE