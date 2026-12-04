from decimal import Decimal

from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.models import Warehouse
from apps.inventory.stock import selectors
from apps.inventory.tests.stock.base import (
    make_movement, make_stock_item, make_stock_variant,
)
from apps.inventory.tests.warehouses.base import make_warehouse


def pks(qs):
    return {obj.pk for obj in qs}


class StockListTests(TestCase):
    def setUp(self):
        _, self.store = make_store()
        _, self.other = make_store()
        self.wh1 = make_warehouse(store=self.store, name="A")
        self.wh2 = make_warehouse(store=self.store, name="B")
        self.central = make_warehouse(name="Central")
        self.v1 = make_stock_variant()
        self.v2 = make_stock_variant()
        self.own1 = make_stock_item(self.wh1, self.v1, self.store, 5)
        self.own2 = make_stock_item(self.wh2, self.v2, self.store, 0)
        self.in_central = make_stock_item(self.central, self.v1, self.store, 2)
        self.platform = make_stock_item(self.central, self.v2, None, 9)
        other_wh = make_warehouse(store=self.other, name="X")
        self.foreign = make_stock_item(other_wh, self.v1, self.other, 4)

    def test_store_stock_includes_central_rows_and_hides_zero(self):
        self.assertEqual(
            pks(selectors.list_store_stock(self.store)),
            {self.own1.pk, self.in_central.pk},
        )

    def test_store_stock_include_zero(self):
        self.assertIn(
            self.own2.pk,
            pks(selectors.list_store_stock(self.store, include_zero=True)),
        )

    def test_store_stock_filters(self):
        self.assertEqual(
            pks(selectors.list_store_stock(self.store, warehouse_id=self.wh1.pk)),
            {self.own1.pk},
        )
        self.assertEqual(
            pks(selectors.list_store_stock(self.store, variant_id=self.v1.pk)),
            {self.own1.pk, self.in_central.pk},
        )

    def test_platform_stock_only_ownerless_rows(self):
        self.assertEqual(pks(selectors.list_platform_stock()), {self.platform.pk})

    def test_list_all_modes(self):
        self.assertEqual(len(selectors.list_all_stock()), 4)
        self.assertEqual(
            pks(selectors.list_all_stock(platform=True)), {self.platform.pk}
        )
        self.assertEqual(
            pks(selectors.list_all_stock(store=self.other)), {self.foreign.pk}
        )

    def test_store_and_platform_together_is_error(self):
        with self.assertRaises(ValueError):
            selectors.list_all_stock(store=self.store, platform=True)

    def test_get_stock_item(self):
        self.assertEqual(
            selectors.get_stock_item(self.central, self.v2, None), self.platform
        )
        self.assertEqual(
            selectors.get_stock_item(self.wh1, self.v1, self.store), self.own1
        )
        self.assertIsNone(selectors.get_stock_item(self.wh1, self.v2, self.store))


class MovementListTests(TestCase):
    def setUp(self):
        _, self.store = make_store()
        self.wh = make_warehouse(store=self.store)
        self.central = make_warehouse(name="Central")
        self.v1 = make_stock_variant()
        self.v2 = make_stock_variant()
        self.item1 = make_stock_item(self.wh, self.v1, self.store, 5)
        self.item2 = make_stock_item(self.wh, self.v2, self.store, 5)
        self.platform_item = make_stock_item(self.central, self.v1, None, 5)
        self.m1 = make_movement(self.item1, kind="opening")
        self.m2 = make_movement(self.item2, kind="adjustment")
        self.m3 = make_movement(self.item1, kind="platform_adjustment")
        self.m4 = make_movement(self.platform_item, kind="platform_adjustment")

    def test_store_movements_exclude_platform_rows(self):
        self.assertEqual(
            pks(selectors.list_store_movements(self.store)),
            {self.m1.pk, self.m2.pk, self.m3.pk},
        )

    def test_filters(self):
        self.assertEqual(
            pks(selectors.list_store_movements(self.store, kind="opening")),
            {self.m1.pk},
        )
        self.assertEqual(
            pks(selectors.list_store_movements(self.store, variant_id=self.v2.pk)),
            {self.m2.pk},
        )
        self.assertEqual(
            pks(selectors.list_store_movements(
                self.store, warehouse_id=self.wh.pk)),
            {self.m1.pk, self.m2.pk, self.m3.pk},
        )

    def test_all_movements_modes(self):
        self.assertEqual(len(selectors.list_all_movements()), 4)
        self.assertEqual(
            pks(selectors.list_all_movements(platform=True)), {self.m4.pk}
        )
        self.assertEqual(
            len(selectors.list_all_movements(store=self.store)), 3
        )

    def test_store_and_platform_together_is_error(self):
        with self.assertRaises(ValueError):
            selectors.list_all_movements(store=self.store, platform=True)


class AvailabilityTests(TestCase):
    def setUp(self):
        _, self.store = make_store()
        _, self.other = make_store()
        self.central = make_warehouse(name="Central")
        self.own = make_warehouse(store=self.store, name="Own")
        self.old = make_warehouse(store=self.store, name="Old")
        Warehouse.objects.filter(pk=self.old.pk).update(
            is_active=False, is_default=False
        )
        self.old.refresh_from_db()
        self.v = make_stock_variant()
        self.empty = make_stock_variant()
        make_stock_item(self.own, self.v, self.store, 5)
        make_stock_item(self.old, self.v, self.store, 3)
        make_stock_item(self.central, self.v, self.store, 2)
        make_stock_item(self.central, self.v, None, 7)
        other_wh = make_warehouse(store=self.other, name="X")
        make_stock_item(other_wh, self.v, self.other, 40)

    def test_pos_and_online(self):
        result = selectors.availability_for_variants(
            self.store, [self.v.pk, self.empty.pk]
        )
        self.assertEqual(result[self.v.pk]["pos_available"], Decimal("5"))
        self.assertEqual(result[self.v.pk]["online_available"], Decimal("7"))

    def test_variant_without_stock_is_zero(self):
        result = selectors.availability_for_variants(self.store, [self.empty.pk])
        self.assertEqual(result[self.empty.pk]["pos_available"], Decimal("0"))
        self.assertEqual(result[self.empty.pk]["online_available"], Decimal("0"))

    def test_platform_available(self):
        result = selectors.platform_available([self.v.pk, self.empty.pk])
        self.assertEqual(result[self.v.pk], Decimal("7"))
        self.assertEqual(result[self.empty.pk], Decimal("0"))