from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.store_products.category_selectors import (
    category_depths,
    category_with_descendant_ids,
    get_store_categories,
    get_store_category,
    list_store_categories,
)

from .base import MISSING_ID
from .category_base import StoreCategoryTestBase


class StoreCategorySelectorTests(StoreCategoryTestBase):
    def names(self, **kwargs):
        return [item.name for item in list_store_categories(self.store, **kwargs)]

    def test_list_contains_only_own_store(self):
        self.shelf("A")
        self.shelf("B", store=self.other_store)
        self.assertEqual(self.names(), ["A"])

    def test_list_is_ordered_by_sort_order_then_id(self):
        self.shelf("Z", sort_order=1)
        self.shelf("A", sort_order=2)
        self.shelf("M", sort_order=1)
        self.assertEqual(self.names(), ["Z", "M", "A"])

    def test_list_can_filter_by_active_state(self):
        self.shelf("On")
        self.shelf("Off", is_active=False)
        self.assertEqual(set(self.names()), {"On", "Off"})
        self.assertEqual(self.names(is_active=True), ["On"])
        self.assertEqual(self.names(is_active=False), ["Off"])

    def test_product_count_counts_direct_links_only(self):
        parent = self.shelf("Parent")
        child = self.shelf("Child", parent=parent)
        self.attach(self.offer(self.red), child)
        self.attach(self.offer(self.blue), child)
        counts = {
            item.name: item.product_count
            for item in list_store_categories(self.store)
        }
        self.assertEqual(counts, {"Parent": 0, "Child": 2})

    def test_product_count_is_zero_without_links(self):
        self.shelf("Empty")
        item = list_store_categories(self.store).get()
        self.assertEqual(item.product_count, 0)

    def test_get_returns_category_with_count(self):
        category = self.shelf("A")
        self.attach(self.offer(self.red), category)
        found = get_store_category(self.store, category.pk)
        self.assertEqual(found.pk, category.pk)
        self.assertEqual(found.product_count, 1)

    def test_get_of_another_store_raises(self):
        foreign = self.shelf("A", store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            get_store_category(self.store, foreign.pk)

    def test_get_of_missing_id_raises(self):
        with self.assertRaises(CatalogItemNotFoundError):
            get_store_category(self.store, MISSING_ID)

    def test_depths_start_from_one(self):
        first = self.shelf("A")
        second = self.shelf("B", parent=first)
        third = self.shelf("C", parent=second)
        self.assertEqual(
            category_depths(self.store),
            {first.pk: 1, second.pk: 2, third.pk: 3},
        )

    def test_depths_contain_only_own_store(self):
        own = self.shelf("A")
        foreign = self.shelf("B", store=self.other_store)
        depths = category_depths(self.store)
        self.assertIn(own.pk, depths)
        self.assertNotIn(foreign.pk, depths)

    def test_descendant_ids_include_self_and_all_levels(self):
        first = self.shelf("A")
        second = self.shelf("B", parent=first)
        third = self.shelf("C", parent=second)
        self.assertEqual(
            set(category_with_descendant_ids(self.store, first)),
            {first.pk, second.pk, third.pk},
        )

    def test_descendant_ids_of_a_leaf_is_itself(self):
        leaf = self.shelf("Leaf")
        self.assertEqual(category_with_descendant_ids(self.store, leaf), [leaf.pk])

    def test_descendant_ids_skip_siblings(self):
        first = self.shelf("A")
        second = self.shelf("B")
        child = self.shelf("Child", parent=first)
        self.assertEqual(
            set(category_with_descendant_ids(self.store, first)),
            {first.pk, child.pk},
        )
        self.assertNotIn(
            second.pk, category_with_descendant_ids(self.store, first)
        )

    def test_list_with_counts_uses_one_query(self):
        category = self.shelf("A")
        self.attach(self.offer(self.red), category)
        with self.assertNumQueries(1):
            list(list_store_categories(self.store))
    def test_get_many_keeps_input_order_and_drops_duplicates(self):
        first = self.shelf("A")
        second = self.shelf("B")
        found = get_store_categories(
            self.store, [second.pk, first.pk, second.pk]
        )
        self.assertEqual([item.pk for item in found], [second.pk, first.pk])

    def test_get_many_with_other_store_category_raises(self):
        foreign = self.shelf("A", store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            get_store_categories(self.store, [foreign.pk])

    def test_get_many_with_missing_id_raises(self):
        own = self.shelf("A")
        with self.assertRaises(CatalogItemNotFoundError):
            get_store_categories(self.store, [own.pk, MISSING_ID])