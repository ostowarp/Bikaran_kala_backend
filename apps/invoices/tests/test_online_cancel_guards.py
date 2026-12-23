"""Tests of cancel_order: the audit name and the invoice lock."""
from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.core.models import AuditLog
from apps.invoices.models import Invoice
from apps.invoices.tests.test_online_cancel import CancelBase


class CancelGuardTests(CancelBase):
    def test_cancel_event_has_its_documented_name(self):
        invoice = self.placed()
        self.cancel(invoice)
        log = AuditLog.objects.get(action="invoice.online_cancelled")
        self.assertEqual(log.target_id, str(invoice.pk))

    def test_cancel_locks_the_invoice_row(self):
        invoice = self.placed()
        with CaptureQueriesContext(connection) as queries:
            self.cancel(invoice)
        table = Invoice._meta.db_table
        locks = [
            item["sql"]
            for item in queries.captured_queries
            if "FOR UPDATE" in item["sql"] and table in item["sql"]
        ]
        self.assertTrue(locks)