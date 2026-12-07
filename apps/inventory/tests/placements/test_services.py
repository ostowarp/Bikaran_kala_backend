from decimal import Decimal
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.catalog.factories import make_unit
from apps.core.models import AuditLog
from apps.inventory.models import (
    StockMovement,
    StockPlacement,
    Warehouse,
    WarehouseLocation,
)
from apps.inventory.placements import services
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
)
from apps.inventory.tests.warehouses.base import make_warehouse


class PlacementServiceBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.wh = make_warehouse(store=cls.store, name="Own")
        cls.stock = make_stock_item(
            cls.wh, make_stock_variant(), owner=cls.store, quantity=10
        )
        cls.loc_a = make_location(cls.wh, "A-1")
        cls.loc_b = make_location(cls.wh, "B-2")

    def place(self, location, quantity, item=None):
        return services.place_stock(
            actor=self.owner,
            store=self.store,
            stock_item=item or self.stock,
            location=location,
            quantity=quantity,
        )

    def move(self, source, target, quantity, item=None):
        return services.move_stock(
            actor=self.owner,
            store=self.store,
            stock_item=item or self.stock,
            source=source,
            target=target,
            quantity=quantity,
        )

    def remove(self, location, quantity, item=None):
        return services.remove_stock(
            actor=self.owner,
            store=self.store,
            stock_item=item or self.stock,
            location=location,
            quantity=quantity,
        )

    def snapshot(self):
        rows = StockPlacement.objects.filter(stock_item=self.stock)
        return {row.location_id: row.quantity for row in rows}

    def events(self, action):
        return AuditLog.objects.filter(action=action)

    def deactivate(self, location):
        WarehouseLocation.objects.filter(pk=location.pk).update(
            is_active=False
        )

    def foreign_location(self):
        other = make_warehouse(store=self.store, name="Second")
        return make_location(other, "A-1")

    def other_store_item(self):
        _owner, store = make_store()
        wh = make_warehouse(store=store, name="Theirs")
        item = make_stock_item(
            wh, make_stock_variant(), owner=store, quantity=5
        )
        return item, make_location(wh, "Z-1")

    def assert_rejected(self, field, func, *args, **kwargs):
        with self.assertRaises(ValidationError) as ctx:
            func(*args, **kwargs)
        self.assertIn(field, ctx.exception.detail)


class PlaceStockTests(PlacementServiceBase):
    def test_place_creates_row_and_logs(self):
        self.place(self.loc_a, "4")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("4")})
        event = self.events(services.PLACED).get()
        self.assertEqual(event.target_type, self.stock._meta.label_lower)
        self.assertEqual(event.target_id, str(self.stock.pk))
        self.assertEqual(
            event.metadata,
            {
                "stock_item_id": self.stock.pk,
                "warehouse_id": self.wh.pk,
                "quantity": "4.000",
                "location_id": self.loc_a.pk,
            },
        )

    def test_place_adds_to_existing_row(self):
        self.place(self.loc_a, "2")
        self.place(self.loc_a, "3")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("5")})

    def test_place_up_to_full_quantity_is_allowed(self):
        self.place(self.loc_a, "6")
        self.place(self.loc_b, "4")
        self.assertEqual(sum(self.snapshot().values()), Decimal("10"))

    def test_place_over_total_is_rejected(self):
        self.place(self.loc_a, "6")
        self.assert_rejected("quantity", self.place, self.loc_b, "5")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("6")})

    def test_place_more_than_stock_is_rejected(self):
        self.assert_rejected("quantity", self.place, self.loc_a, "11")
        self.assertEqual(self.snapshot(), {})

    def test_bad_quantities_are_rejected(self):
        for value in ("0", "-1", "abc"):
            with self.subTest(value=value):
                self.assert_rejected("quantity", self.place, self.loc_a, value)
        self.assertEqual(self.snapshot(), {})

    def test_fraction_is_rejected_for_whole_unit(self):
        self.assert_rejected("quantity", self.place, self.loc_a, "1.5")

    def test_fraction_is_allowed_for_decimal_unit(self):
        variant = make_stock_variant(unit=make_unit(allows_decimal=True))
        item = make_stock_item(
            self.wh, variant, owner=self.store, quantity=5
        )
        self.place(self.loc_a, "2.5", item=item)
        row = StockPlacement.objects.get(stock_item=item)
        self.assertEqual(row.quantity, Decimal("2.5"))

    def test_inactive_location_is_rejected(self):
        self.deactivate(self.loc_a)
        self.assert_rejected("location", self.place, self.loc_a, "1")
        self.assertEqual(self.snapshot(), {})

    def test_inactive_warehouse_is_rejected(self):
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)
        self.assert_rejected("location", self.place, self.loc_a, "1")
        self.assertEqual(self.snapshot(), {})

    def test_location_of_another_warehouse_is_rejected(self):
        foreign = self.foreign_location()
        self.assert_rejected("location", self.place, foreign, "1")
        self.assertEqual(self.snapshot(), {})

    def test_stock_of_another_store_is_rejected(self):
        item, location = self.other_store_item()
        self.assert_rejected("stock_item", self.place, location, "1", item)
        self.assertEqual(StockPlacement.objects.count(), 0)

    def test_failed_log_rolls_back_the_placement(self):
        with patch.object(services, "log_event", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.place(self.loc_a, "4")
        self.assertEqual(self.snapshot(), {})

    def test_place_does_not_touch_stock_or_ledger(self):
        self.place(self.loc_a, "4")
        self.stock.refresh_from_db()
        self.assertEqual(self.stock.quantity, Decimal("10"))
        self.assertEqual(StockMovement.objects.count(), 0)


class MoveStockTests(PlacementServiceBase):
    def test_move_part_of_a_row_and_log(self):
        self.place(self.loc_a, "6")
        self.move(self.loc_a, self.loc_b, "2")
        self.assertEqual(
            self.snapshot(),
            {self.loc_a.pk: Decimal("4"), self.loc_b.pk: Decimal("2")},
        )
        event = self.events(services.MOVED).get()
        self.assertEqual(event.metadata["source_location_id"], self.loc_a.pk)
        self.assertEqual(event.metadata["target_location_id"], self.loc_b.pk)
        self.assertEqual(event.metadata["quantity"], "2.000")
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_move_all_deletes_the_source_row(self):
        self.place(self.loc_a, "6")
        self.move(self.loc_a, self.loc_b, "6")
        self.assertEqual(self.snapshot(), {self.loc_b.pk: Decimal("6")})

    def test_move_adds_to_existing_target(self):
        self.place(self.loc_a, "6")
        self.place(self.loc_b, "3")
        self.move(self.loc_a, self.loc_b, "2")
        self.assertEqual(
            self.snapshot(),
            {self.loc_a.pk: Decimal("4"), self.loc_b.pk: Decimal("5")},
        )

    def test_move_more_than_source_is_rejected(self):
        self.place(self.loc_a, "6")
        before = self.snapshot()
        self.assert_rejected(
            "quantity", self.move, self.loc_a, self.loc_b, "7"
        )
        self.assertEqual(self.snapshot(), before)

    def test_move_from_missing_row_is_rejected(self):
        self.assert_rejected(
            "quantity", self.move, self.loc_a, self.loc_b, "1"
        )
        self.assertEqual(self.snapshot(), {})

    def test_move_to_same_location_is_rejected(self):
        self.place(self.loc_a, "6")
        self.assert_rejected(
            "target", self.move, self.loc_a, self.loc_a, "1"
        )
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("6")})

    def test_move_to_inactive_target_is_rejected(self):
        self.place(self.loc_a, "6")
        self.deactivate(self.loc_b)
        self.assert_rejected(
            "target", self.move, self.loc_a, self.loc_b, "1"
        )
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("6")})

    def test_move_from_inactive_source_is_allowed(self):
        self.place(self.loc_a, "6")
        self.deactivate(self.loc_a)
        self.move(self.loc_a, self.loc_b, "6")
        self.assertEqual(self.snapshot(), {self.loc_b.pk: Decimal("6")})

    def test_target_of_another_warehouse_is_rejected(self):
        self.place(self.loc_a, "6")
        foreign = self.foreign_location()
        self.assert_rejected("target", self.move, self.loc_a, foreign, "1")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("6")})

    def test_source_of_another_warehouse_is_rejected(self):
        self.place(self.loc_a, "6")
        foreign = self.foreign_location()
        self.assert_rejected("source", self.move, foreign, self.loc_b, "1")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("6")})

    def test_failed_log_rolls_back_the_move(self):
        self.place(self.loc_a, "6")
        with patch.object(services, "log_event", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.move(self.loc_a, self.loc_b, "2")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("6")})


class RemoveStockTests(PlacementServiceBase):
    def test_remove_part_of_a_row_and_log(self):
        self.place(self.loc_a, "6")
        self.remove(self.loc_a, "2")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("4")})
        event = self.events(services.REMOVED).get()
        self.assertEqual(event.metadata["location_id"], self.loc_a.pk)
        self.assertEqual(event.metadata["quantity"], "2.000")
        self.assertEqual(StockMovement.objects.count(), 0)

    def test_remove_all_deletes_the_row(self):
        self.place(self.loc_a, "6")
        self.remove(self.loc_a, "6")
        self.assertEqual(self.snapshot(), {})

    def test_remove_more_than_row_is_rejected(self):
        self.place(self.loc_a, "6")
        self.assert_rejected("quantity", self.remove, self.loc_a, "7")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("6")})

    def test_remove_from_missing_row_is_rejected(self):
        self.assert_rejected("quantity", self.remove, self.loc_a, "1")

    def test_remove_from_inactive_location_is_allowed(self):
        self.place(self.loc_a, "6")
        self.deactivate(self.loc_a)
        self.remove(self.loc_a, "6")
        self.assertEqual(self.snapshot(), {})

    def test_remove_from_inactive_warehouse_is_allowed(self):
        self.place(self.loc_a, "6")
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)
        self.remove(self.loc_a, "2")
        self.assertEqual(self.snapshot(), {self.loc_a.pk: Decimal("4")})

    def test_stock_of_another_store_is_rejected(self):
        item, location = self.other_store_item()
        self.assert_rejected("stock_item", self.remove, location, "1", item)