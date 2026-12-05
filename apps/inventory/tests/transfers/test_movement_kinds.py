from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.inventory.models import StockItem, StockMovement
from apps.inventory.stock.services import apply_movement
from apps.inventory.tests.stock.base import (
    make_stock_item, make_stock_variant, make_store_product,
)
from apps.inventory.tests.warehouses.base import make_warehouse

IN = "transfer_in"
OUT = "transfer_out"


class TransferMovementTests(TestCase):
    def setUp(self):
        self.user, self.store = make_store()
        self.wh = make_warehouse(self.store, "S1")
        self.variant = make_stock_variant()
        make_store_product(self.store, self.variant, self.user)

    def move(self, kind, change, warehouse=None, owner="store", **extra):
        return apply_movement(
            actor=self.user, warehouse=warehouse or self.wh,
            variant=self.variant,
            owner=self.store if owner == "store" else owner,
            kind=kind, change=change, **extra,
        )

    def test_first_transfer_in_keeps_its_kind(self):
        movement = self.move(IN, "5")
        self.assertEqual(movement.kind, IN)
        self.assertEqual(movement.change, Decimal("5"))
        self.assertEqual(movement.quantity_after, Decimal("5"))
        self.assertEqual(StockItem.objects.get().quantity, Decimal("5"))

    def test_transfer_out_reduces_stock(self):
        make_stock_item(self.wh, self.variant, self.store, 10)
        movement = self.move(OUT, "-4")
        self.assertEqual(movement.kind, OUT)
        self.assertEqual(movement.change, Decimal("-4"))
        self.assertEqual(movement.quantity_after, Decimal("6"))

    def test_transfer_out_without_enough_stock_rejected(self):
        make_stock_item(self.wh, self.variant, self.store, 3)
        with self.assertRaises(ValidationError) as ctx:
            self.move(OUT, "-4")
        self.assertIn("change", ctx.exception.detail)
        self.assertEqual(StockItem.objects.get().quantity, Decimal("3"))
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_transfer_out_on_missing_row_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.move(OUT, "-1")
        self.assertIn("change", ctx.exception.detail)
        self.assertEqual(StockItem.objects.count(), 0)

    def test_wrong_sign_is_a_programming_error(self):
        make_stock_item(self.wh, self.variant, self.store, 10)
        with self.assertRaises(ValueError):
            self.move(IN, "-1")
        with self.assertRaises(ValueError):
            self.move(OUT, "1")
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_reference_is_saved(self):
        movement = self.move(
            IN, "2", reference_type="inventory.stocktransfer", reference_id="7"
        )
        self.assertEqual(movement.reference_type, "inventory.stocktransfer")
        self.assertEqual(movement.reference_id, "7")

    def test_inactive_warehouse_rejects_in_but_allows_out(self):
        make_stock_item(self.wh, self.variant, self.store, 5)
        self.wh.is_active = False
        self.wh.save()
        with self.assertRaises(ValidationError) as ctx:
            self.move(IN, "1")
        self.assertIn("warehouse_id", ctx.exception.detail)
        self.move(OUT, "-1")
        self.assertEqual(StockItem.objects.get().quantity, Decimal("4"))

    def test_platform_goods_in_central_warehouse(self):
        central = make_warehouse(None, "C1")
        movement = self.move(IN, "3", warehouse=central, owner=None)
        self.assertEqual(movement.kind, IN)
        self.assertIsNone(StockItem.objects.get().owner)