from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
)
from apps.catalog.models import StoreProduct
from apps.catalog.store_products import services
from apps.pricing.factories import make_tax_class

from .base import StoreProductTestBase

BAD_DAYS = [-1, 3651, True, 1.5, "7", None]


class AddTaxWarrantyTests(StoreProductTestBase):
    def add(self, variant, store=None, **values):
        return services.add_store_product(
            actor=self.owner, store=store or self.store, variant=variant, **values
        )

    def test_adds_with_tax_class_and_warranty(self):
        tax_class = make_tax_class(store=self.store, name="Ten percent")
        offer = self.add(
            self.red,
            tax_class=tax_class,
            warranty_days=10,
            warranty_provider="  Maker Co  ",
        )
        offer.refresh_from_db()
        self.assertEqual(offer.tax_class_id, tax_class.pk)
        self.assertEqual(offer.warranty_days, 10)
        self.assertEqual(offer.warranty_provider, "Maker Co")

    def test_defaults_without_tax_and_warranty(self):
        offer = self.add(self.red)
        self.assertIsNone(offer.tax_class)
        self.assertEqual(offer.warranty_days, 0)
        self.assertEqual(offer.warranty_provider, "")

    def test_foreign_tax_class_is_not_found(self):
        foreign = make_tax_class(store=self.other_store, name="Other")
        with self.assertRaises(CatalogItemNotFoundError):
            self.add(self.red, tax_class=foreign)
        self.assertFalse(StoreProduct.objects.filter(variant=self.red).exists())

    def test_inactive_tax_class_is_rejected(self):
        old = make_tax_class(store=self.store, name="Old", is_active=False)
        with self.assertRaises(CatalogValidationError):
            self.add(self.red, tax_class=old)

    def test_non_tax_class_object_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.add(self.red, tax_class=5)

    def test_invalid_warranty_days_are_rejected(self):
        for value in BAD_DAYS:
            with self.subTest(value=value):
                with self.assertRaises(CatalogValidationError):
                    self.add(self.red, warranty_days=value)

    def test_too_long_provider_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.add(self.red, warranty_days=7, warranty_provider="x" * 101)

    def test_provider_must_be_text(self):
        with self.assertRaises(CatalogValidationError):
            self.add(self.red, warranty_days=7, warranty_provider=5)

    def test_provider_without_warranty_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.add(self.red, warranty_provider="Maker Co")

    def test_none_provider_means_empty(self):
        offer = self.add(self.red, warranty_days=7, warranty_provider=None)
        self.assertEqual(offer.warranty_provider, "")

    def test_blank_provider_with_zero_days_is_fine(self):
        offer = self.add(self.red, warranty_provider="   ")
        self.assertEqual(offer.warranty_provider, "")


class UpdateTaxWarrantyTests(StoreProductTestBase):
    def update(self, item, **changes):
        return services.update_store_product(
            actor=self.owner,
            store=self.store,
            store_product=item,
            **changes,
        )

    def test_sets_tax_class(self):
        item = self.offer(self.red)
        tax_class = make_tax_class(store=self.store, name="Ten percent")
        self.update(item, tax_class=tax_class)
        item.refresh_from_db()
        self.assertEqual(item.tax_class_id, tax_class.pk)

    def test_clears_tax_class_with_none(self):
        tax_class = make_tax_class(store=self.store, name="Ten percent")
        item = self.offer(self.red, tax_class=tax_class)
        self.update(item, tax_class=None)
        item.refresh_from_db()
        self.assertIsNone(item.tax_class_id)

    def test_foreign_tax_class_is_not_found(self):
        foreign = make_tax_class(store=self.other_store, name="Other")
        item = self.offer(self.red)
        with self.assertRaises(CatalogItemNotFoundError):
            self.update(item, tax_class=foreign)
        item.refresh_from_db()
        self.assertIsNone(item.tax_class_id)

    def test_inactive_tax_class_is_rejected_for_new_link(self):
        old = make_tax_class(store=self.store, name="Old", is_active=False)
        item = self.offer(self.red)
        with self.assertRaises(CatalogValidationError):
            self.update(item, tax_class=old)

    def test_inactive_tax_class_already_linked_is_kept(self):
        tax_class = make_tax_class(store=self.store, name="Ten percent")
        item = self.offer(self.red, tax_class=tax_class)
        tax_class.is_active = False
        tax_class.save()
        self.update(item, tax_class=tax_class, warranty_days=5)
        item.refresh_from_db()
        self.assertEqual(item.tax_class_id, tax_class.pk)
        self.assertEqual(item.warranty_days, 5)

    def test_changes_warranty(self):
        item = self.offer(self.red)
        self.update(item, warranty_days=20, warranty_provider="Maker Co")
        item.refresh_from_db()
        self.assertEqual(item.warranty_days, 20)
        self.assertEqual(item.warranty_provider, "Maker Co")

    def test_zero_days_with_existing_provider_is_rejected(self):
        item = self.offer(self.red, warranty_days=7, warranty_provider="Maker Co")
        with self.assertRaises(CatalogValidationError):
            self.update(item, warranty_days=0)
        item.refresh_from_db()
        self.assertEqual(item.warranty_days, 7)

    def test_zero_days_with_empty_provider_clears_warranty(self):
        item = self.offer(self.red, warranty_days=7, warranty_provider="Maker Co")
        self.update(item, warranty_days=0, warranty_provider="")
        item.refresh_from_db()
        self.assertEqual(item.warranty_days, 0)
        self.assertEqual(item.warranty_provider, "")

    def test_provider_alone_is_rejected_without_warranty(self):
        item = self.offer(self.red)
        with self.assertRaises(CatalogValidationError):
            self.update(item, warranty_provider="Maker Co")

    def test_provider_alone_is_allowed_with_warranty(self):
        item = self.offer(self.red, warranty_days=7)
        self.update(item, warranty_provider="Maker Co")
        item.refresh_from_db()
        self.assertEqual(item.warranty_provider, "Maker Co")

    def test_invalid_warranty_days_are_rejected(self):
        item = self.offer(self.red)
        for value in BAD_DAYS:
            with self.subTest(value=value):
                with self.assertRaises(CatalogValidationError):
                    self.update(item, warranty_days=value)

    def test_unrelated_update_ignores_old_inconsistent_state(self):
        item = self.offer(self.red, warranty_days=0, warranty_provider="Legacy")
        self.update(item, is_active=False)
        item.refresh_from_db()
        self.assertFalse(item.is_active)
        self.assertEqual(item.warranty_provider, "Legacy")