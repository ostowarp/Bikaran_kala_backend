"""Shared setup of the sale creation tests."""
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.inventory.models import StockItem, StockMovement
from apps.inventory.stock.services import adjust_stock
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules
from apps.invoices.models import Invoice, InvoiceCounter
from apps.invoices.sales import services as sale_services
from apps.invoices.tests.sale_price_base import SalePriceBase

ROW_WORD = "\u0631\u062f\u06cc\u0641"


class SaleCreateBase(SalePriceBase):
    """A store with one warehouse, and helpers to sell from it."""

    def setUp(self):
        super().setUp()
        self.actor = self.owner
        self.warehouse = make_warehouse(self.store, name="Own")

    def make_sellable(self, price="100000", stock="10", warehouse=None):
        """A priced variant of the store; price or stock may be None."""
        variant = self.make_item()
        if price is not None:
            self.set_price(variant, price)
        if stock is not None:
            adjust_stock(
                actor=self.actor,
                store=self.store,
                warehouse=warehouse or self.warehouse,
                variant=variant,
                change=stock,
            )
        return variant

    @staticmethod
    def line(variant, quantity=1, **extra):
        return {
            "variant_id": variant.pk,
            "quantity": Decimal(str(quantity)),
            **extra,
        }

    def body(self, lines, **over):
        return {"warehouse_id": self.warehouse.pk, "lines": lines, **over}

    def sell(self, lines, **over):
        return sale_services.create_sale_invoice(
            actor=self.actor,
            store=self.store,
            data=self.body(lines, **over),
        )

    def rejected(self, lines, **over):
        """Sell, expect a ValidationError and return its detail."""
        with self.assertRaises(ValidationError) as ctx:
            self.sell(lines, **over)
        return ctx.exception.detail

    def item_of(self, variant, warehouse=None):
        return StockItem.objects.filter(
            warehouse=warehouse or self.warehouse,
            variant=variant,
            owner=self.store,
        ).first()

    def stock_of(self, variant, warehouse=None):
        item = self.item_of(variant, warehouse)
        return item.quantity if item else Decimal("0")

    def counter(self):
        row = InvoiceCounter.objects.filter(
            store=self.store, kind=rules.KIND_SALE
        ).first()
        return row.last_number if row else 0

    def assert_nothing_sold(self):
        """No invoice, no number used and no sale_out movement."""
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(self.counter(), 0)
        moves = StockMovement.objects.filter(kind="sale_out")
        self.assertFalse(moves.exists())