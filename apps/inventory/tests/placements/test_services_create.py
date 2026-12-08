from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.inventory.models import StockPlacement, Warehouse, WarehouseLocation
from apps.inventory.placements import services
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
)
from apps.inventory.tests.warehouses.base import make_warehouse

PLACED = "stock_placement.placed"
CAN = {"create": True, "can_create": True}


class ByCodeBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.wh = make_warehouse(self.store, "Main")
        self.item = make_stock_item(
            self.wh,
            make_stock_variant(),
            owner=self.store,
            quantity=Decimal("10"),
        )

    def call(self, item=None, **kwargs):
        data = {"code": "A-9", "quantity": "4"}
        data.update(kwargs)
        services.place_stock_by_code(
            actor=self.owner,
            store=self.store,
            stock_item=item or self.item,
            **data,
        )

    def keys(self, **kwargs):
        item = kwargs.pop("item", None)
        with self.assertRaises(ValidationError) as ctx:
            self.call(item, **kwargs)
        return set(ctx.exception.detail)

    def nothing_written(self):
        self.assertEqual(WarehouseLocation.objects.count(), 0)
        self.assertEqual(StockPlacement.objects.count(), 0)
        self.assertEqual(AuditLog.objects.filter(action=PLACED).count(), 0)


class FoundTests(ByCodeBase):
    def test_finds_by_code_ignoring_case_and_zeros(self):
        loc = make_location(self.wh, "A-3")
        self.call(code="a-03")
        row = StockPlacement.objects.get()
        self.assertEqual(row.location_id, loc.pk)
        self.assertEqual(row.quantity, Decimal("4"))
        self.assertEqual(WarehouseLocation.objects.count(), 1)

    def test_existing_location_is_used_even_with_create(self):
        loc = make_location(self.wh, "A-3")
        self.call(code="A-3", **CAN)
        self.assertEqual(StockPlacement.objects.get().location_id, loc.pk)
        self.assertEqual(WarehouseLocation.objects.count(), 1)

    def test_same_code_in_another_warehouse_is_not_used(self):
        second = make_warehouse(self.store, "Second")
        make_location(second, "A-9")
        self.assertEqual(self.keys(code="A-9"), {"location_code"})
        self.assertEqual(StockPlacement.objects.count(), 0)

    def test_inactive_location_error_uses_the_code_key(self):
        loc = make_location(self.wh, "A-9")
        loc.is_active = False
        loc.save()
        self.assertEqual(self.keys(code="A-9"), {"location_code"})
        self.assertEqual(StockPlacement.objects.count(), 0)


class MissingTests(ByCodeBase):
    def test_missing_without_create_is_rejected(self):
        self.assertEqual(self.keys(), {"location_code"})
        self.nothing_written()

    def test_create_without_permission_is_rejected(self):
        keys = self.keys(create=True, can_create=False)
        self.assertEqual(keys, {"create_if_missing"})
        self.nothing_written()

    def test_permission_without_the_flag_does_not_create(self):
        keys = self.keys(create=False, can_create=True)
        self.assertEqual(keys, {"location_code"})
        self.nothing_written()


class CreateTests(ByCodeBase):
    def test_creates_the_location_and_places(self):
        self.call(code=" a-9 ", **CAN)
        loc = WarehouseLocation.objects.get()
        self.assertEqual(loc.code, "A-9")
        self.assertEqual(loc.warehouse_id, self.wh.pk)
        row = StockPlacement.objects.get()
        self.assertEqual(row.location_id, loc.pk)
        self.assertEqual(row.quantity, Decimal("4"))
        self.assertEqual(AuditLog.objects.filter(action=PLACED).count(), 1)

    def test_same_code_elsewhere_does_not_block_creation(self):
        second = make_warehouse(self.store, "Second")
        make_location(second, "A-9")
        self.call(**CAN)
        mine = WarehouseLocation.objects.filter(warehouse=self.wh)
        self.assertEqual(mine.count(), 1)
        self.assertEqual(WarehouseLocation.objects.count(), 2)

    def test_too_much_rolls_back_the_new_location(self):
        self.assertEqual(self.keys(quantity="11", **CAN), {"quantity"})
        self.nothing_written()

    def test_bad_quantity_creates_nothing(self):
        self.assertEqual(self.keys(quantity="abc", **CAN), {"quantity"})
        self.nothing_written()

    def test_inactive_warehouse_creates_nothing(self):
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)
        self.assertEqual(self.keys(**CAN), {"warehouse"})
        self.nothing_written()

    def test_central_row_is_rejected(self):
        central = make_warehouse(None, "Central")
        item = make_stock_item(
            central,
            make_stock_variant(),
            owner=self.store,
            quantity=Decimal("5"),
        )
        self.assertEqual(self.keys(item=item, **CAN), {"stock_item"})
        self.nothing_written()

    def test_item_of_another_store_is_rejected(self):
        _, other = make_store()
        item = make_stock_item(
            make_warehouse(other, "Other"),
            make_stock_variant(),
            owner=other,
            quantity=Decimal("4"),
        )
        self.assertEqual(self.keys(item=item, **CAN), {"stock_item"})
        self.nothing_written()

    def test_bad_codes_are_rejected(self):
        for value in ("", "   ", "a b", "-x", "A" * 33, None, 5):
            with self.subTest(code=value):
                keys = self.keys(code=value, **CAN)
                self.assertEqual(keys, {"location_code"})
        self.nothing_written()