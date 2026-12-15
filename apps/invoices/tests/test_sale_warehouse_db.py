"""Database rule: a purchase invoice always has a warehouse."""
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules
from apps.invoices.models import Invoice

CONSTRAINT = "invoice_purchase_requires_warehouse"


class PurchaseWarehouseConstraintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _, cls.store = make_store()
        cls.warehouse = make_warehouse(cls.store)
        cls.user = make_user()

    def build(self, **extra):
        values = {
            "kind": rules.KIND_SALE,
            "issuer_type": rules.ISSUER_STORE,
            "store": self.store,
            "warehouse": self.warehouse,
            "created_by": self.user,
            "number": 1,
            "issuer_name": "Shop",
            "subtotal": 1000,
            "discount_total": 100,
            "tax_total": 90,
            "total": 990,
        }
        values.update(extra)
        return Invoice.objects.create(**values)

    def test_purchase_without_a_warehouse_is_refused(self):
        with self.assertRaises(IntegrityError) as ctx:
            with transaction.atomic():
                self.build(kind=rules.KIND_PURCHASE, warehouse=None)
        self.assertIn(CONSTRAINT, str(ctx.exception))
        self.assertEqual(Invoice.objects.count(), 0)

    def test_purchase_with_a_warehouse_is_saved(self):
        invoice = self.build(kind=rules.KIND_PURCHASE)
        self.assertEqual(invoice.warehouse_id, self.warehouse.pk)

    def test_sale_without_a_warehouse_is_saved(self):
        invoice = self.build(warehouse=None)
        invoice.refresh_from_db()
        self.assertIsNone(invoice.warehouse_id)
        self.assertEqual(Invoice.objects.count(), 1)