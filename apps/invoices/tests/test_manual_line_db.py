"""Database constraints of the manual (service) invoice lines."""
from decimal import Decimal

from django.db import IntegrityError, transaction

from apps.invoices.models import InvoiceLine
from apps.invoices.tests.sale_create_base import SaleCreateBase


class ManualLineConstraintTests(SaleCreateBase):
    def setUp(self):
        super().setUp()
        self.invoice = self.sell(
            [{"name": "Repair", "quantity": 1, "unit_price": 1000}]
        )

    def make_line(self, **extra):
        values = {
            "invoice": self.invoice,
            "position": 2,
            "variant": None,
            "product_name": "Service",
            "quantity": Decimal("1"),
            "unit_price": 100,
            "line_total": 100,
        }
        values.update(extra)
        return InvoiceLine.objects.create(**values)

    def assert_rejected(self, **extra):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_line(**extra)

    def test_line_without_variant_is_saved(self):
        line = self.make_line()
        line.refresh_from_db()
        self.assertIsNone(line.variant_id)
        self.assertEqual(self.invoice.lines.count(), 2)

    def test_line_without_variant_needs_a_name(self):
        self.assert_rejected(product_name="")

    def test_line_without_variant_has_no_warehouse(self):
        self.assert_rejected(warehouse=self.warehouse)

    def test_goods_line_keeps_blank_name_and_warehouse(self):
        line = self.make_line(
            variant=self.make_sellable(),
            product_name="",
            warehouse=self.warehouse,
        )
        line.refresh_from_db()
        self.assertEqual(line.warehouse_id, self.warehouse.pk)
        self.assertEqual(line.product_name, "")