from django.test import TestCase

from apps.access.factories import make_store
from apps.inventory.locations import rules, selectors
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_location


class LocationSelectorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _, store = make_store()
        cls.wh = make_warehouse(store=store, name="Own")
        other = make_warehouse(store=store, name="Other")
        cls.root = make_location(cls.wh, "A-03")
        cls.child = make_location(cls.wh, "A-3-02", is_active=False)
        cls.near = make_location(cls.wh, "A-30")
        cls.foreign = make_location(other, "A-3")

    def test_list_is_scoped_and_includes_inactive_by_default(self):
        self.assertCountEqual(
            selectors.list_locations(self.wh),
            [self.root, self.child, self.near],
        )

    def test_prefix_matches_self_and_children_but_not_a_similar_code(self):
        prefix = rules.clean_prefix("a-03")
        rows = selectors.list_locations(self.wh, prefix=prefix)
        self.assertCountEqual(rows, [self.root, self.child])

    def test_active_filter_works_in_both_directions_with_prefix(self):
        prefix = rules.clean_prefix("a-03")
        for active, expected in ((True, self.root), (False, self.child)):
            with self.subTest(active=active):
                rows = selectors.list_locations(
                    self.wh, prefix=prefix, is_active=active
                )
                self.assertEqual(list(rows), [expected])

    def test_detail_cannot_cross_warehouse_boundary(self):
        get = selectors.get_location
        self.assertEqual(get(self.wh, self.child.pk), self.child)
        self.assertIsNone(get(self.wh, self.foreign.pk))

    def test_central_locations_are_not_returned(self):
        central = make_warehouse(name="Central")
        row = make_location(central, "C-1")
        self.assertFalse(selectors.list_locations(central).exists())
        self.assertIsNone(selectors.get_location(central, row.pk))