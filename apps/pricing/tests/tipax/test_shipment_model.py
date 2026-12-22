"""Database rules of the TipaxShipment model."""

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules
from apps.invoices.models import Invoice
from apps.pricing.models import TipaxShipment


class ShipmentModelBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        _, cls.store = make_store()
        _, cls.other_store = make_store()
        cls.user = make_user()
        cls.central = make_warehouse(None, name="Central")
        cls.invoice = cls.online_invoice(1)
        cls.other_invoice = cls.online_invoice(2)

    @classmethod
    def online_invoice(cls, number):
        return Invoice.objects.create(
            kind=rules.KIND_ONLINE,
            issuer_type=rules.ISSUER_PLATFORM,
            store=None,
            warehouse=cls.central,
            created_by=cls.user,
            number=number,
            issuer_name="Platform",
            buyer=cls.user,
            buyer_name="Ali Rezaei",
            counterparty_name="Maryam",
            counterparty_phone="09121234567",
            delivery_province="Tehran",
            delivery_city="Tehran",
            delivery_address="Valiasr St",
        )

    def make(self, code, **extra):
        values = {
            "invoice": self.invoice,
            "store": self.store,
            "secondary_trace_code": code,
            "origin_latitude": "35.7001",
            "origin_longitude": "51.4002",
        }
        values.update(extra)
        return TipaxShipment.objects.create(**values)

    def assert_rejected(self, code, **extra):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make(code, **extra)


class ShipmentModelTests(ShipmentModelBase):
    def test_status_values(self):
        self.assertEqual(
            set(TipaxShipment.Status.values),
            {"pending", "registered", "failed", "cancelled"},
        )

    def test_defaults(self):
        row = self.make("c-1")
        row.refresh_from_db()
        self.assertEqual(row.status, "pending")
        self.assertEqual(row.tracking_code, "")
        self.assertEqual(row.correlation_id, "")
        self.assertEqual(row.error_message, "")
        self.assertIsNotNone(row.created_at)
        self.assertIsNotNone(row.updated_at)

    def test_origin_is_kept_as_text(self):
        row = self.make("c-1")
        row.refresh_from_db()
        self.assertEqual(row.origin_latitude, "35.7001")
        self.assertEqual(row.origin_longitude, "51.4002")

    def test_str_is_trace_code(self):
        self.assertEqual(str(self.make("c-77")), "c-77")

    def test_two_pending_same_pair_rejected(self):
        self.make("c-1")
        self.assert_rejected("c-2")

    def test_pending_after_registered_rejected(self):
        self.make("c-1", status="registered", tracking_code="T-100")
        self.assert_rejected("c-2")

    def test_two_registered_same_pair_rejected(self):
        self.make("c-1", status="registered", tracking_code="T-100")
        self.assert_rejected(
            "c-2", status="registered", tracking_code="T-200"
        )

    def test_failed_rows_can_repeat(self):
        self.make("c-1", status="failed")
        self.make("c-2", status="failed")
        self.make("c-3")
        self.assertEqual(self.invoice.tipax_shipments.count(), 3)

    def test_new_pending_after_failed_allowed(self):
        self.make("c-1", status="failed")
        row = self.make("c-2")
        self.assertEqual(row.status, "pending")

    def test_other_store_same_invoice_allowed(self):
        self.make("c-1")
        self.make("c-2", store=self.other_store)
        self.assertEqual(self.invoice.tipax_shipments.count(), 2)

    def test_other_invoice_same_store_allowed(self):
        self.make("c-1")
        self.make("c-2", invoice=self.other_invoice)
        self.assertEqual(self.store.tipax_shipments.count(), 2)

    def test_duplicate_trace_code_rejected(self):
        self.make("c-1")
        self.assert_rejected("c-1", invoice=self.other_invoice)

    def test_unknown_status_rejected(self):
        self.assert_rejected("c-1", status="bogus")

    def test_registered_without_tracking_code_rejected(self):
        self.assert_rejected("c-1", status="registered")

    def test_registered_with_tracking_code_allowed(self):
        row = self.make("c-1", status="registered", tracking_code="T-1")
        row.refresh_from_db()
        self.assertEqual(row.tracking_code, "T-1")

    def test_related_names(self):
        self.make("c-1")
        self.make("c-2", store=self.other_store)
        self.assertEqual(self.invoice.tipax_shipments.count(), 2)
        self.assertEqual(self.store.tipax_shipments.count(), 1)
        self.assertEqual(self.other_store.tipax_shipments.count(), 1)

    def test_newest_first(self):
        first = self.make("c-1")
        second = self.make("c-2", status="failed")
        self.assertEqual(
            list(TipaxShipment.objects.all()), [second, first]
        )