"""Tests for the sale_out movement kind."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement
from apps.inventory.placements.selectors import placed_total
from apps.inventory.placements.services import place_stock
from apps.inventory.stock.services import (
    KIND_SALE_OUT,
    adjust_stock,
    apply_movement,
)
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_movement, make_stock_variant, make_store_product


class SaleOutTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.wh = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()
        make_store_product(cls.store, cls.variant, cls.owner)
        cls.opening = adjust_stock(
            actor=cls.owner, store=cls.store, warehouse=cls.wh,
            variant=cls.variant, change="10",
        )
        cls.item = cls.opening.stock_item

    def sell(self, change="-2", *, warehouse=None, **extra):
        return apply_movement(
            actor=self.owner, warehouse=warehouse or self.wh,
            variant=self.variant, owner=self.store,
            kind=KIND_SALE_OUT, change=change, **extra,
        )

    def assert_no_sale(self):
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("10"))
        ids = self.item.movements.values_list("pk", flat=True)
        self.assertEqual(list(ids), [self.opening.pk])
        logs = AuditLog.objects.filter(action="stock.sale_out")
        self.assertFalse(logs.exists())

    def test_sale_decreases_stock(self):
        movement = self.sell()
        self.item.refresh_from_db()
        movement.refresh_from_db()
        self.assertEqual(StockMovement.Kind.SALE_OUT.value, "sale_out")
        self.assertEqual(movement.kind, "sale_out")
        self.assertEqual(movement.stock_item_id, self.item.pk)
        self.assertEqual(movement.change, Decimal("-2"))
        self.assertEqual(movement.quantity_after, Decimal("8"))
        self.assertEqual(self.item.quantity, Decimal("8"))
        self.assertEqual(self.item.movements.count(), 2)

    def test_positive_change_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            self.sell("2")
        self.assert_no_sale()

    def test_insufficient_stock_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.sell("-11")
        self.assertIn("change", ctx.exception.detail)
        self.assert_no_sale()

    def test_sale_in_empty_warehouse_creates_no_item(self):
        empty = make_warehouse(store=self.store, name="Empty")
        with self.assertRaises(ValidationError) as ctx:
            self.sell(warehouse=empty)
        self.assertIn("change", ctx.exception.detail)
        self.assertFalse(StockItem.objects.filter(warehouse=empty).exists())
        self.assert_no_sale()

    def test_database_rejects_a_positive_sale(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_movement(
                self.item, kind=StockMovement.Kind.SALE_OUT,
                actor=self.owner, change="2", quantity_after=Decimal("12"),
            )
        self.assert_no_sale()

    def test_sale_is_logged_once(self):
        self.sell()
        logs = AuditLog.objects.filter(action="stock.sale_out")
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs.get().target_id, str(self.item.pk))

    def test_invoice_reference_is_saved(self):
        movement = self.sell(
            reference_type="invoices.invoice", reference_id="15"
        )
        movement.refresh_from_db()
        self.assertEqual(movement.reference_type, "invoices.invoice")
        self.assertEqual(movement.reference_id, "15")

    def test_sale_takes_unplaced_units_first(self):
        location = make_location(self.wh)
        place_stock(
            actor=self.owner, store=self.store, stock_item=self.item,
            location=location, quantity=Decimal("8"),
        )
        self.assertEqual(placed_total(self.item), Decimal("8"))

        movement = self.sell("-5", from_locations=True)
        self.item.refresh_from_db()
        movement.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("5"))
        self.assertEqual(placed_total(self.item), Decimal("5"))
        self.assertTrue(movement.placement_sources)