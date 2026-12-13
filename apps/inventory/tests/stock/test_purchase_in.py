"""Tests of the purchase_in movement kind."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement, Warehouse
from apps.inventory.stock.services import KIND_PURCHASE_IN, apply_movement
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import (
    make_movement,
    make_stock_item,
    make_stock_variant,
    make_store_product,
)

Kind = StockMovement.Kind


class PurchaseInConstraintTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.warehouse = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()
        cls.item = make_stock_item(
            cls.warehouse, cls.variant, owner=cls.store
        )

    def test_kind_value(self):
        self.assertEqual(Kind.PURCHASE_IN.value, "purchase_in")

    def test_increase_is_accepted(self):
        make_movement(self.item, kind=Kind.PURCHASE_IN, change="1")
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_decrease_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_movement(self.item, kind=Kind.PURCHASE_IN, change="-1")


class PurchaseInServiceTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.wh = make_warehouse(store=self.store)
        self.variant = make_stock_variant()
        make_store_product(self.store, self.variant, self.owner)

    def buy(self, change="10", variant=None, **extra):
        return apply_movement(
            actor=self.owner, warehouse=self.wh,
            variant=variant or self.variant, owner=self.store,
            kind=KIND_PURCHASE_IN, change=change, **extra,
        )

    def test_first_purchase_keeps_its_own_kind(self):
        movement = self.buy("10")
        self.assertEqual(movement.kind, "purchase_in")
        self.assertEqual(movement.quantity_after, Decimal("10"))
        self.assertEqual(StockItem.objects.get().quantity, Decimal("10"))

    def test_second_purchase_adds_up(self):
        self.buy("10")
        second = self.buy("5")
        self.assertEqual(second.quantity_after, Decimal("15"))
        self.assertEqual(StockMovement.objects.count(), 2)

    def test_reference_is_saved(self):
        movement = self.buy(
            "3", reference_type="invoices.invoice", reference_id="5"
        )
        self.assertEqual(movement.reference_type, "invoices.invoice")
        self.assertEqual(movement.reference_id, "5")

    def test_decrease_with_this_kind_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            self.buy("-1")
        self.assertEqual(StockMovement.objects.count(), 0)
        self.assertEqual(StockItem.objects.count(), 0)

    def test_product_not_in_the_store_is_rejected(self):
        other = make_stock_variant()
        with self.assertRaises(ValidationError) as ctx:
            self.buy(variant=other)
        self.assertIn("variant_id", ctx.exception.detail)
        self.assertEqual(StockItem.objects.count(), 0)

    def test_inactive_warehouse_is_rejected(self):
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)
        self.wh.refresh_from_db()
        with self.assertRaises(ValidationError) as ctx:
            self.buy()
        self.assertIn("warehouse_id", ctx.exception.detail)
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_log_event_uses_the_purchase_action(self):
        movement = self.buy("4")
        logs = AuditLog.objects.filter(action="stock.purchase_in")
        self.assertEqual(logs.count(), 1)
        self.assertEqual(
            logs.get().target_id, str(movement.stock_item_id)
        )