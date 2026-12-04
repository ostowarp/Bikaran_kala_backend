from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store, make_user
from apps.catalog.factories import make_unit
from apps.inventory.models import StockItem, StockMovement, Warehouse
from apps.inventory.stock.services import adjust_stock, platform_adjust_stock
from apps.inventory.tests.stock.base import make_stock_variant, make_store_product
from apps.inventory.tests.warehouses.base import make_warehouse

REASON = "شمارش دوباره انبار"


class SellerAdjustTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.wh = make_warehouse(store=self.store)
        self.variant = make_stock_variant()
        make_store_product(self.store, self.variant, self.owner)

    def adjust(self, change, variant=None, warehouse=None, **extra):
        return adjust_stock(
            actor=self.owner, store=self.store,
            warehouse=warehouse or self.wh, variant=variant or self.variant,
            change=change, **extra,
        )

    def assertField(self, ctx, field):
        self.assertIn(field, ctx.exception.detail)

    def test_first_is_opening_then_adjustment(self):
        first = self.adjust("10")
        second = self.adjust("-3")
        self.assertEqual(first.kind, "opening")
        self.assertEqual(second.kind, "adjustment")
        self.assertEqual(second.quantity_after, Decimal("7"))
        self.assertEqual(StockItem.objects.get().quantity, Decimal("7"))

    def test_reason_is_saved_and_optional(self):
        self.assertEqual(self.adjust("1").reason, "")
        self.assertEqual(self.adjust("1", reason=REASON).reason, REASON)

    def test_below_zero_rejected_and_nothing_changes(self):
        self.adjust("5")
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("-6")
        self.assertField(ctx, "change")
        self.assertEqual(StockItem.objects.get().quantity, Decimal("5"))
        self.assertEqual(StockMovement.objects.count(), 1)

    def test_decrease_on_missing_row_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("-1")
        self.assertField(ctx, "change")
        self.assertEqual(StockItem.objects.count(), 0)

    def test_zero_change_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("0")
        self.assertField(ctx, "change")

    def test_over_max_rejected(self):
        self.adjust("999999999")
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1")
        self.assertField(ctx, "change")

    def test_other_store_warehouse_rejected(self):
        _, other = make_store()
        foreign = make_warehouse(store=other)
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1", warehouse=foreign)
        self.assertField(ctx, "warehouse_id")

    def test_central_warehouse_rejected_for_seller(self):
        central = make_warehouse(name="Central")
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1", warehouse=central)
        self.assertField(ctx, "warehouse_id")

    def test_variant_without_store_product_rejected(self):
        stranger = make_stock_variant()
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1", variant=stranger)
        self.assertField(ctx, "variant_id")

    def test_inactive_warehouse_blocks_increase_but_not_decrease(self):
        self.adjust("5")
        Warehouse.objects.filter(pk=self.wh.pk).update(
            is_active=False, is_default=False
        )
        self.wh.refresh_from_db()
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1")
        self.assertField(ctx, "warehouse_id")
        self.adjust("-2")
        self.assertEqual(StockItem.objects.get().quantity, Decimal("3"))

    def test_inactive_variant_blocks_increase_but_not_decrease(self):
        self.adjust("5")
        self.variant.is_active = False
        self.variant.save()
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1")
        self.assertField(ctx, "variant_id")
        self.adjust("-1")
        self.assertEqual(StockItem.objects.get().quantity, Decimal("4"))

    def test_decimal_rejected_for_integer_unit(self):
        variant = make_stock_variant(unit=make_unit(allows_decimal=False))
        make_store_product(self.store, variant, self.owner)
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1.5", variant=variant)
        self.assertField(ctx, "change")

    def test_decimal_rejected_without_unit(self):
        variant = make_stock_variant(unit=None)
        make_store_product(self.store, variant, self.owner)
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("1.5", variant=variant)
        self.assertField(ctx, "change")

    def test_decimal_accepted_for_decimal_unit(self):
        variant = make_stock_variant(unit=make_unit(allows_decimal=True))
        make_store_product(self.store, variant, self.owner)
        movement = self.adjust("1.5", variant=variant)
        self.assertEqual(movement.quantity_after, Decimal("1.500"))


class PlatformAdjustTests(TestCase):
    def setUp(self):
        self.admin = make_user()
        self.central = make_warehouse(name="Central")
        self.variant = make_stock_variant()

    def adjust(self, change="10", owner=None, warehouse=None, variant=None,
               reason=REASON):
        return platform_adjust_stock(
            actor=self.admin, owner=owner, warehouse=warehouse or self.central,
            variant=variant or self.variant, change=change, reason=reason,
        )

    def test_platform_row_is_platform_adjustment_even_first_time(self):
        movement = self.adjust("10")
        self.assertEqual(movement.kind, "platform_adjustment")
        self.assertIsNone(movement.stock_item.owner)
        self.assertEqual(movement.quantity_after, Decimal("10"))

    def test_short_reason_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.adjust(reason="abc")
        self.assertIn("reason", ctx.exception.detail)

    def test_missing_reason_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.adjust(reason="")
        self.assertIn("reason", ctx.exception.detail)

    def test_unapproved_product_rejected_in_central(self):
        draft = make_stock_variant(status="draft")
        with self.assertRaises(ValidationError) as ctx:
            self.adjust(variant=draft)
        self.assertIn("variant_id", ctx.exception.detail)

    def test_below_zero_rejected(self):
        self.adjust("2")
        with self.assertRaises(ValidationError) as ctx:
            self.adjust("-3")
        self.assertIn("change", ctx.exception.detail)

    def test_seller_owner_in_central_needs_store_product(self):
        owner, store = make_store()
        with self.assertRaises(ValidationError) as ctx:
            self.adjust(owner=store)
        self.assertIn("variant_id", ctx.exception.detail)
        make_store_product(store, self.variant, owner)
        movement = self.adjust(owner=store)
        self.assertEqual(movement.stock_item.owner, store)
        self.assertEqual(movement.kind, "platform_adjustment")

    def test_platform_owner_in_seller_warehouse_rejected(self):
        _, store = make_store()
        wh = make_warehouse(store=store)
        with self.assertRaises(ValidationError) as ctx:
            self.adjust(warehouse=wh)
        self.assertIn("warehouse_id", ctx.exception.detail)

    def test_other_seller_owner_in_seller_warehouse_rejected(self):
        owner, store = make_store()
        _, other = make_store()
        wh = make_warehouse(store=store)
        make_store_product(other, self.variant, owner)
        with self.assertRaises(ValidationError) as ctx:
            self.adjust(owner=other, warehouse=wh)
        self.assertIn("warehouse_id", ctx.exception.detail)