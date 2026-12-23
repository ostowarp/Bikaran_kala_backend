"""Tests for the sale_return movement kind."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.catalog.models import ProductVariant
from apps.core.models import AuditLog
from apps.inventory.models import StockMovement, Warehouse
from apps.inventory.stock.services import (
    KIND_ADJUSTMENT,
    KIND_SALE_OUT,
    KIND_SALE_RETURN,
    apply_movement,
)
from apps.inventory.stock.services import adjust_stock
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_movement, make_stock_variant, make_store_product


class SaleReturnTests(TestCase):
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

    def move(self, kind, change, **extra):
        return apply_movement(
            actor=self.owner, warehouse=self.wh, variant=self.variant,
            owner=self.store, kind=kind, change=change, **extra,
        )

    def sell_then_return(self):
        self.move(KIND_SALE_OUT, "-2")
        return self.move(KIND_SALE_RETURN, "2")

    def returns(self):
        return StockMovement.objects.filter(kind="sale_return")

    def test_return_increases_stock(self):
        movement = self.sell_then_return()
        self.item.refresh_from_db()
        movement.refresh_from_db()
        self.assertEqual(
            StockMovement.Kind.SALE_RETURN.value, "sale_return"
        )
        self.assertEqual(movement.kind, "sale_return")
        self.assertEqual(movement.change, Decimal("2"))
        self.assertEqual(movement.quantity_after, Decimal("10"))
        self.assertEqual(self.item.quantity, Decimal("10"))
        self.assertEqual(self.item.movements.count(), 3)

    def test_negative_change_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            self.move(KIND_SALE_RETURN, "-2")
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("10"))
        self.assertEqual(self.returns().count(), 0)

    def test_database_rejects_a_negative_return(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_movement(
                self.item, kind=StockMovement.Kind.SALE_RETURN,
                actor=self.owner, change="-2", quantity_after=Decimal("8"),
            )
        self.assertEqual(self.returns().count(), 0)

    def test_database_accepts_a_positive_return(self):
        make_movement(
            self.item, kind=StockMovement.Kind.SALE_RETURN,
            actor=self.owner, change="2", quantity_after=Decimal("12"),
        )
        self.assertEqual(self.returns().count(), 1)

    def test_return_is_logged_once(self):
        self.sell_then_return()
        logs = AuditLog.objects.filter(action="stock.sale_return")
        self.assertEqual(logs.count(), 1)
        self.assertEqual(logs.get().target_id, str(self.item.pk))

    def test_invoice_reference_is_saved(self):
        self.move(KIND_SALE_OUT, "-2")
        movement = self.move(
            KIND_SALE_RETURN, "2",
            reference_type="invoices.invoice", reference_id="15",
        )
        movement.refresh_from_db()
        self.assertEqual(movement.reference_type, "invoices.invoice")
        self.assertEqual(movement.reference_id, "15")

    def test_return_goes_back_to_an_off_warehouse(self):
        self.move(KIND_SALE_OUT, "-2")
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)
        self.wh.refresh_from_db()
        self.move(KIND_SALE_RETURN, "2")
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("10"))

    def test_return_goes_back_for_an_off_variant(self):
        self.move(KIND_SALE_OUT, "-2")
        ProductVariant.objects.filter(pk=self.variant.pk).update(
            is_active=False
        )
        self.move(KIND_SALE_RETURN, "2")
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("10"))

    def test_other_increase_still_needs_an_active_warehouse(self):
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)
        self.wh.refresh_from_db()
        with self.assertRaises(ValidationError) as ctx:
            self.move(KIND_ADJUSTMENT, "1")
        self.assertIn("warehouse_id", ctx.exception.detail)
        self.item.refresh_from_db()
        self.assertEqual(self.item.quantity, Decimal("10"))