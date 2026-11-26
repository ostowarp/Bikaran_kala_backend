from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.catalog.models import StoreCategory, StoreProductCategory

from .base import StoreProductTestBase


class StoreCategoryModelTests(StoreProductTestBase):
    def shelf(self, name="Drinks", store=None, parent=None):
        return StoreCategory.objects.create(
            store=store or self.store, name=name, parent=parent
        )

    def test_defaults(self):
        category = self.shelf()
        self.assertIsNone(category.parent)
        self.assertEqual(category.sort_order, 0)
        self.assertTrue(category.is_active)

    def test_limits(self):
        self.assertEqual(StoreCategory.MAX_DEPTH, 3)
        self.assertEqual(StoreCategory.MAX_PER_PRODUCT, 10)

    def test_root_name_is_unique_inside_one_store(self):
        self.shelf("Drinks")
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.shelf("Drinks")

    def test_same_root_name_is_allowed_in_another_store(self):
        self.shelf("Drinks")
        self.shelf("Drinks", store=self.other_store)
        self.assertEqual(StoreCategory.objects.filter(name="Drinks").count(), 2)

    def test_child_name_is_unique_under_one_parent(self):
        parent = self.shelf("Drinks")
        self.shelf("Juice", parent=parent)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.shelf("Juice", parent=parent)

    def test_same_child_name_is_allowed_under_different_parents(self):
        first = self.shelf("Drinks")
        second = self.shelf("Snacks")
        self.shelf("Small", parent=first)
        self.shelf("Small", parent=second)
        self.assertEqual(StoreCategory.objects.filter(name="Small").count(), 2)

    def test_parent_with_children_cannot_be_deleted(self):
        parent = self.shelf("Drinks")
        self.shelf("Juice", parent=parent)
        with self.assertRaises(ProtectedError):
            parent.delete()


class StoreProductCategoryModelTests(StoreProductTestBase):
    def shelf(self, name="Drinks"):
        return StoreCategory.objects.create(store=self.store, name=name)

    def attach(self, store_product, category):
        return StoreProductCategory.objects.create(
            store_product=store_product, store_category=category
        )

    def test_pair_is_unique(self):
        store_product = self.offer(self.red)
        category = self.shelf()
        self.attach(store_product, category)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.attach(store_product, category)

    def test_product_can_be_in_several_categories(self):
        store_product = self.offer(self.red)
        self.attach(store_product, self.shelf("Drinks"))
        self.attach(store_product, self.shelf("Discounts"))
        self.assertEqual(store_product.category_links.count(), 2)

    def test_category_can_hold_several_products(self):
        category = self.shelf()
        self.attach(self.offer(self.red), category)
        self.attach(self.offer(self.blue), category)
        self.assertEqual(category.product_links.count(), 2)

    def test_category_with_products_cannot_be_deleted(self):
        category = self.shelf()
        self.attach(self.offer(self.red), category)
        with self.assertRaises(ProtectedError):
            category.delete()

    def test_removing_a_link_keeps_both_sides(self):
        store_product = self.offer(self.red)
        category = self.shelf()
        link = self.attach(store_product, category)
        link.delete()
        store_product.refresh_from_db()
        category.refresh_from_db()
        self.assertEqual(category.product_links.count(), 0)