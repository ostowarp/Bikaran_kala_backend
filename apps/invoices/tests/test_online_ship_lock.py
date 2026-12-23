"""Tests: a cancel and a Tipax registration cannot pass each other."""

from django.db import connection
from django.test.utils import CaptureQueriesContext
from rest_framework.exceptions import ValidationError

from apps.invoices.models import Invoice
from apps.invoices.rules import STATUS_VOID
from apps.invoices.tests.test_online_place_shipments import ShipBase
from apps.pricing.models import TipaxShipment
from apps.pricing.tests.tipax.test_shipment_services import ANSWER


class ShipLockTests(ShipBase):
    def test_void_in_database_stops_a_stale_invoice(self):
        invoice, _ref = self.place([self.item_row()], total=140000)
        Invoice.objects.filter(pk=invoice.pk).update(status=STATUS_VOID)
        self.assertEqual(invoice.status, "issued")
        with self.assertRaises(ValidationError):
            self.ship(self.store, invoice, ANSWER)
        self.assertEqual(TipaxShipment.objects.count(), 0)
        self.assertEqual(self.transport.calls, [])

    def test_pending_row_is_saved_under_a_lock(self):
        invoice, _ref = self.place([self.item_row()], total=140000)
        with CaptureQueriesContext(connection) as queries:
            self.ship(self.store, invoice, ANSWER)
        table = Invoice._meta.db_table
        locks = [
            q["sql"]
            for q in queries.captured_queries
            if "FOR UPDATE" in q["sql"] and table in q["sql"]
        ]
        self.assertTrue(locks)