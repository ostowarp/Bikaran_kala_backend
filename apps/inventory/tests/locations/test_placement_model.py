from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.models import StockPlacement
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
)
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_location


def make_placement(stock_item, location, quantity="1"):
    return StockPlacement.objects.create(
        stock_item=stock_item,
        location=location,
        quantity=Decimal(quantity),
    )


class StockPlacementTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.wh = make_warehouse(store=cls.store, name="Own")
        cls.stock = make_stock_item(
            cls.wh, make_stock_variant(), owner=cls.store, quantity=10
        )
        cls.loc_a = make_location(cls.wh, "A-1")
        cls.loc_b = make_location(cls.wh, "B-2")

    def test_create_and_str(self):
        placement = make_placement(self.stock, self.loc_a, "4")
        placement.refresh_from_db()
        self.assertEqual(placement.quantity, Decimal("4"))
        expected = f"{self.stock.pk} @ {self.loc_a.pk}: 4.000"
        self.assertEqual(str(placement), expected)

    def test_fractional_quantity_is_kept(self):
        placement = make_placement(self.stock, self.loc_a, "2.5")
        placement.refresh_from_db()
        self.assertEqual(placement.quantity, Decimal("2.5"))

    def test_zero_quantity_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_placement(self.stock, self.loc_a, "0")

    def test_negative_quantity_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_placement(self.stock, self.loc_a, "-1")

    def test_same_stock_and_location_twice_is_rejected(self):
        make_placement(self.stock, self.loc_a, "1")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                make_placement(self.stock, self.loc_a, "2")

    def test_one_stock_row_in_two_locations(self):
        make_placement(self.stock, self.loc_a, "1")
        make_placement(self.stock, self.loc_b, "2")
        self.assertEqual(self.stock.placements.count(), 2)

    def test_two_stock_rows_in_one_location(self):
        other = make_stock_item(
            self.wh, make_stock_variant(), owner=self.store, quantity=5
        )
        make_placement(self.stock, self.loc_a, "1")
        make_placement(other, self.loc_a, "1")
        self.assertEqual(self.loc_a.placements.count(), 2)

    def test_location_with_placement_cannot_be_deleted(self):
        make_placement(self.stock, self.loc_a, "1")
        with self.assertRaises(ProtectedError):
            self.loc_a.delete()

    def test_stock_row_with_placement_cannot_be_deleted(self):
        make_placement(self.stock, self.loc_a, "1")
        with self.assertRaises(ProtectedError):
            self.stock.delete()

    def test_placements_are_ordered_by_location(self):
        make_placement(self.stock, self.loc_b, "1")
        make_placement(self.stock, self.loc_a, "1")
        ids = list(self.stock.placements.values_list("location_id", flat=True))
        self.assertEqual(ids, [self.loc_a.pk, self.loc_b.pk])