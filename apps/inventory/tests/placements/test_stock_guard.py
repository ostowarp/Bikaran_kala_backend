from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.catalog.factories import make_unit
from apps.inventory.models import StockItem, StockMovement, StockPlacement
from apps.inventory.stock import services
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.warehouses.base import make_warehouse


class StockGuardTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.wh = make_warehouse(store=cls.store, name="Own")
        cls.variant = make_stock_variant()
        make_store_product(cls.store, cls.variant, cls.owner)
        cls.stock = make_stock_item(
            cls.wh, cls.variant, owner=cls.store, quantity=10
        )
        cls.loc_a = make_location(cls.wh, "A-1")
        cls.loc_b = make_location(cls.wh, "B-2")
        StockPlacement.objects.create(
            stock_item=cls.stock, location=cls.loc_a, quantity=3
        )

    def run_change(self, change, kind=None):
        if kind is None:
            return services.adjust_stock(
                actor=self.owner,
                store=self.store,
                warehouse=self.wh,
                variant=self.variant,
                change=change,
            )
        return services.apply_movement(
            actor=self.owner,
            warehouse=self.wh,
            variant=self.variant,
            owner=self.store,
            kind=kind,
            change=change,
        )

    def assert_blocked(self, change, kind=None):
        with self.assertRaises(ValidationError) as ctx:
            self.run_change(change, kind)
        self.assertIn("change", ctx.exception.detail)

    def quantity(self):
        return StockItem.objects.get(pk=self.stock.pk).quantity

    def test_decrease_to_exactly_placed_total_allowed(self):
        self.run_change("-7")
        self.assertEqual(self.quantity(), Decimal("3"))

    def test_decrease_that_leaves_free_part_allowed(self):
        self.run_change("-5")
        self.assertEqual(self.quantity(), Decimal("5"))

    def test_decrease_below_placed_total_rejected(self):
        self.assert_blocked("-8")
        self.assertEqual(self.quantity(), Decimal("10"))
        self.assertEqual(StockMovement.objects.count(), 0)
        placement = StockPlacement.objects.get()
        self.assertEqual(placement.quantity, Decimal("3"))

    def test_fully_placed_item_cannot_decrease(self):
        StockPlacement.objects.create(
            stock_item=self.stock, location=self.loc_b, quantity=7
        )
        self.assert_blocked("-1")
        self.assertEqual(self.quantity(), Decimal("10"))

    def test_increase_allowed(self):
        self.run_change("5")
        self.assertEqual(self.quantity(), Decimal("15"))

    def test_increase_allowed_even_if_data_inconsistent(self):
        StockItem.objects.filter(pk=self.stock.pk).update(quantity=1)
        self.run_change("1")
        self.assertEqual(self.quantity(), Decimal("2"))

    def test_without_placements_can_decrease_to_zero(self):
        StockPlacement.objects.all().delete()
        self.run_change("-10")
        self.assertEqual(self.quantity(), Decimal("0"))

    def test_other_items_placements_do_not_count(self):
        other_variant = make_stock_variant()
        make_store_product(self.store, other_variant, self.owner)
        other = make_stock_item(
            self.wh, other_variant, owner=self.store, quantity=5
        )
        StockPlacement.objects.create(
            stock_item=other, location=self.loc_a, quantity=5
        )
        self.run_change("-7")
        self.assertEqual(self.quantity(), Decimal("3"))

    def test_transfer_out_kind_rejected(self):
        self.assert_blocked("-8", services.KIND_TRANSFER_OUT)
        self.assertEqual(self.quantity(), Decimal("10"))

    def test_count_out_kind_rejected(self):
        self.assert_blocked("-8", services.KIND_COUNT_OUT)
        self.assertEqual(self.quantity(), Decimal("10"))


class DecimalStockGuardTests(TestCase):
    def test_decimal_boundary(self):
        owner, store = make_store()
        wh = make_warehouse(store=store, name="Own")
        variant = make_stock_variant(unit=make_unit(allows_decimal=True))
        make_store_product(store, variant, owner)
        item = make_stock_item(wh, variant, owner=store, quantity="2.500")
        loc = make_location(wh, "A-1")
        StockPlacement.objects.create(
            stock_item=item, location=loc, quantity="1.250"
        )

        def adjust(change):
            return services.adjust_stock(
                actor=owner,
                store=store,
                warehouse=wh,
                variant=variant,
                change=change,
            )

        with self.assertRaises(ValidationError) as ctx:
            adjust("-1.251")
        self.assertIn("change", ctx.exception.detail)
        adjust("-1.250")
        item.refresh_from_db()
        self.assertEqual(item.quantity, Decimal("1.250"))