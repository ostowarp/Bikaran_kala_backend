from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.warehouses import selectors

from .base import make_warehouse


def names(queryset):
    return [w.name for w in queryset]


class WarehouseSelectorTests(TestCase):
    def setUp(self):
        _owner, self.store = make_store()
        _other_owner, self.other = make_store()

    def test_lists_only_own_store_default_first(self):
        make_warehouse(self.store, "b")
        make_warehouse(self.store, "a")
        make_warehouse(self.store, "c", is_default=True)
        make_warehouse(self.other, "z")
        self.assertEqual(
            names(selectors.list_store_warehouses(self.store)), ["c", "a", "b"]
        )

    def test_active_filter(self):
        make_warehouse(self.store, "on")
        make_warehouse(self.store, "off", is_active=False)
        self.assertEqual(
            names(selectors.list_store_warehouses(self.store, is_active=True)), ["on"]
        )
        self.assertEqual(
            names(selectors.list_store_warehouses(self.store, is_active=False)),
            ["off"],
        )

    def test_central_list_excludes_store_warehouses(self):
        make_warehouse(None, "central")
        make_warehouse(self.store, "mine")
        self.assertEqual(names(selectors.list_central_warehouses()), ["central"])

    def test_get_own_warehouse(self):
        warehouse = make_warehouse(self.store)
        self.assertEqual(
            selectors.get_store_warehouse(self.store, warehouse.pk), warehouse
        )

    def test_get_other_store_warehouse_is_none(self):
        warehouse = make_warehouse(self.other)
        self.assertIsNone(selectors.get_store_warehouse(self.store, warehouse.pk))

    def test_central_id_through_store_is_none(self):
        central = make_warehouse(None)
        self.assertIsNone(selectors.get_store_warehouse(self.store, central.pk))

    def test_get_central_warehouse_and_store_id_is_none(self):
        central = make_warehouse(None, "c")
        mine = make_warehouse(self.store, "m")
        self.assertEqual(selectors.get_central_warehouse(central.pk), central)
        self.assertIsNone(selectors.get_central_warehouse(mine.pk))