from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
)
from apps.catalog.models import StoreCategory, StoreProductCategory
from apps.catalog.store_products.category_services import (
    create_store_category,
    set_product_categories,
    update_store_category,
)

from .category_base import StoreCategoryTestBase


class CreateStoreCategoryTests(StoreCategoryTestBase):
    def create(self, **overrides):
        values = {"actor": self.owner, "store": self.store, "name": "Drinks"}
        values.update(overrides)
        return create_store_category(**values)

    def test_creates_root_category(self):
        category = self.create(name="  Drinks  ")
        self.assertEqual(category.name, "Drinks")
        self.assertIsNone(category.parent)
        self.assertEqual(category.store, self.store)
        self.assertEqual(category.sort_order, 0)

    def test_creates_child_category(self):
        parent = self.shelf("Drinks")
        child = self.create(name="Juice", parent=parent, sort_order=5)
        self.assertEqual(child.parent, parent)
        self.assertEqual(child.sort_order, 5)

    def test_blank_name_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.create(name="   ")

    def test_too_long_name_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.create(name="x" * 101)

    def test_duplicate_root_name_is_rejected(self):
        self.shelf("Drinks")
        with self.assertRaises(CatalogValidationError):
            self.create(name="Drinks")

    def test_same_name_is_allowed_in_another_store(self):
        self.shelf("Drinks", store=self.other_store)
        self.create(name="Drinks")
        self.assertEqual(StoreCategory.objects.filter(name="Drinks").count(), 2)

    def test_duplicate_child_name_is_rejected(self):
        parent = self.shelf("Drinks")
        self.shelf("Juice", parent=parent)
        with self.assertRaises(CatalogValidationError):
            self.create(name="Juice", parent=parent)

    def test_parent_of_another_store_is_rejected(self):
        foreign = self.shelf("Drinks", store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            self.create(name="Juice", parent=foreign)

    def test_third_level_is_allowed(self):
        first = self.shelf("A")
        second = self.shelf("B", parent=first)
        third = self.create(name="C", parent=second)
        self.assertEqual(third.parent, second)

    def test_fourth_level_is_rejected(self):
        first = self.shelf("A")
        second = self.shelf("B", parent=first)
        third = self.shelf("C", parent=second)
        with self.assertRaises(CatalogValidationError):
            self.create(name="D", parent=third)

    def test_negative_sort_order_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.create(sort_order=-1)


class UpdateStoreCategoryTests(StoreCategoryTestBase):
    def update(self, category, **changes):
        return update_store_category(
            actor=self.owner, store=self.store, category=category, **changes
        )

    def test_renames_category(self):
        category = self.shelf("Drinks")
        updated = self.update(category, name="  Beverages  ")
        self.assertEqual(updated.name, "Beverages")

    def test_rename_to_sibling_name_is_rejected(self):
        self.shelf("Snacks")
        category = self.shelf("Drinks")
        with self.assertRaises(CatalogValidationError):
            self.update(category, name="Snacks")

    def test_rename_to_own_name_is_fine(self):
        category = self.shelf("Drinks")
        self.assertEqual(self.update(category, name="Drinks").name, "Drinks")

    def test_deactivates_and_reactivates(self):
        category = self.shelf("Drinks")
        self.assertFalse(self.update(category, is_active=False).is_active)
        self.assertTrue(self.update(category, is_active=True).is_active)

    def test_changes_sort_order(self):
        category = self.shelf("Drinks")
        self.assertEqual(self.update(category, sort_order=7).sort_order, 7)

    def test_moves_to_another_parent(self):
        first = self.shelf("A")
        second = self.shelf("B")
        leaf = self.shelf("Leaf", parent=first)
        self.assertEqual(self.update(leaf, parent=second).parent, second)

    def test_moves_to_root(self):
        parent = self.shelf("Drinks")
        child = self.shelf("Juice", parent=parent)
        self.assertIsNone(self.update(child, parent=None).parent)

    def test_cannot_become_its_own_parent(self):
        category = self.shelf("Drinks")
        with self.assertRaises(CatalogValidationError):
            self.update(category, parent=category)

    def test_cannot_move_under_own_descendant(self):
        top = self.shelf("Top")
        child = self.shelf("Child", parent=top)
        with self.assertRaises(CatalogValidationError):
            self.update(top, parent=child)

    def test_move_that_makes_tree_too_deep_is_rejected(self):
        top = self.shelf("Top")
        self.shelf("Sub", parent=top)
        first = self.shelf("P")
        second = self.shelf("Q", parent=first)
        with self.assertRaises(CatalogValidationError):
            self.update(top, parent=second)

    def test_leaf_can_move_to_third_level(self):
        leaf = self.shelf("Leaf")
        first = self.shelf("P")
        second = self.shelf("Q", parent=first)
        self.assertEqual(self.update(leaf, parent=second).parent, second)

    def test_unknown_field_is_rejected(self):
        category = self.shelf("Drinks")
        with self.assertRaises(CatalogValidationError):
            self.update(category, color="red")

    def test_category_of_another_store_is_not_found(self):
        foreign = self.shelf("Drinks", store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            self.update(foreign, name="Hacked")

    def test_parent_of_another_store_is_not_found(self):
        category = self.shelf("Drinks")
        foreign = self.shelf("Other", store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            self.update(category, parent=foreign)

    def test_update_without_changes_returns_category(self):
        category = self.shelf("Drinks")
        self.assertEqual(self.update(category).pk, category.pk)


class SetProductCategoriesTests(StoreCategoryTestBase):
    def setUp(self):
        super().setUp()
        self.store_product = self.offer(self.red)

    def put(self, categories, store_product=None, store=None):
        return set_product_categories(
            actor=self.owner,
            store=store or self.store,
            store_product=store_product or self.store_product,
            categories=categories,
        )

    def ids(self, store_product=None):
        return set(
            StoreProductCategory.objects.filter(
                store_product=store_product or self.store_product
            ).values_list("store_category_id", flat=True)
        )

    def test_sets_categories(self):
        first = self.shelf("A")
        second = self.shelf("B")
        self.put([first, second])
        self.assertEqual(self.ids(), {first.pk, second.pk})

    def test_new_list_replaces_old_list(self):
        first = self.shelf("A")
        second = self.shelf("B")
        third = self.shelf("C")
        self.put([first, second])
        kept_before = StoreProductCategory.objects.get(store_category=second).pk
        self.put([second, third])
        self.assertEqual(self.ids(), {second.pk, third.pk})
        kept_after = StoreProductCategory.objects.get(store_category=second).pk
        self.assertEqual(kept_before, kept_after)

    def test_empty_list_clears_categories(self):
        self.put([self.shelf("A")])
        self.put([])
        self.assertEqual(self.ids(), set())

    def test_duplicates_in_input_are_ignored(self):
        category = self.shelf("A")
        self.put([category, category])
        self.assertEqual(self.store_product.category_links.count(), 1)

    def test_more_than_ten_categories_is_rejected(self):
        shelves = [self.shelf(f"C{number}") for number in range(11)]
        with self.assertRaises(CatalogValidationError):
            self.put(shelves)
        self.assertEqual(self.ids(), set())

    def test_exactly_ten_categories_is_allowed(self):
        shelves = [self.shelf(f"C{number}") for number in range(10)]
        self.put(shelves)
        self.assertEqual(len(self.ids()), 10)

    def test_inactive_category_is_rejected_for_new_link(self):
        inactive = self.shelf("Old", is_active=False)
        with self.assertRaises(CatalogValidationError):
            self.put([inactive])
        self.assertEqual(self.ids(), set())

    def test_existing_link_to_inactive_category_is_kept(self):
        first = self.shelf("A")
        self.put([first])
        StoreCategory.objects.filter(pk=first.pk).update(is_active=False)
        second = self.shelf("B")
        self.put([first, second])
        self.assertEqual(self.ids(), {first.pk, second.pk})

    def test_link_to_inactive_category_can_be_dropped(self):
        first = self.shelf("A")
        self.put([first])
        StoreCategory.objects.filter(pk=first.pk).update(is_active=False)
        self.put([])
        self.assertEqual(self.ids(), set())

    def test_category_of_another_store_is_not_found(self):
        foreign = self.shelf("A", store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            self.put([foreign])
        self.assertEqual(self.ids(), set())

    def test_store_product_of_another_store_is_not_found(self):
        foreign_offer = self.offer(self.red, store=self.other_store)
        category = self.shelf("A")
        with self.assertRaises(CatalogItemNotFoundError):
            self.put([category], store_product=foreign_offer)

    def test_other_products_are_untouched(self):
        second_offer = self.offer(self.blue)
        first = self.shelf("A")
        second = self.shelf("B")
        self.put([first])
        self.put([second], store_product=second_offer)
        self.assertEqual(self.ids(), {first.pk})
        self.assertEqual(self.ids(second_offer), {second.pk})