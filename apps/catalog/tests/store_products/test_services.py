from apps.catalog.exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
    ImmutableFieldError,
)
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, ProductVariant, StoreProduct
from apps.catalog.store_products import services

from .base import Status, StoreProductTestBase


class AddStoreProductTests(StoreProductTestBase):
    def add(self, variant, store=None, **values):
        return services.add_store_product(
            actor=self.owner, store=store or self.store, variant=variant, **values
        )

    def test_adds_offer_for_own_draft_variant(self):
        draft = make_product(
            store=self.store, created_by=self.owner, status=Status.DRAFT
        )
        variant = make_variant(draft, is_default=True)
        offer = self.add(variant)
        self.assertEqual(offer.store_id, self.store.pk)
        self.assertEqual(offer.variant_id, variant.pk)
        self.assertEqual(offer.created_by_id, self.owner.pk)
        self.assertTrue(offer.is_active)
        self.assertEqual(offer.sku, "")
        draft.refresh_from_db()
        self.assertEqual(draft.status, Status.DRAFT)

    def test_adds_offer_for_approved_variant_of_other_store(self):
        _product, variant = self.foreign(Status.APPROVED)
        offer = self.add(variant)
        self.assertEqual(offer.variant_id, variant.pk)

    def test_sku_is_stripped(self):
        offer = self.add(self.red, sku="  A1  ")
        self.assertEqual(offer.sku, "A1")

    def test_does_not_copy_catalog_rows(self):
        products = CatalogProduct.objects.count()
        variants = ProductVariant.objects.count()
        self.add(self.red)
        self.add(self.red, store=self.other_store)
        self.assertEqual(CatalogProduct.objects.count(), products)
        self.assertEqual(ProductVariant.objects.count(), variants)
        self.assertEqual(StoreProduct.objects.filter(variant=self.red).count(), 2)

    def test_same_variant_twice_in_one_store_is_rejected(self):
        self.add(self.red)
        with self.assertRaises(CatalogValidationError):
            self.add(self.red)
        self.assertEqual(StoreProduct.objects.filter(store=self.store).count(), 1)

    def test_same_variant_in_another_store_is_allowed(self):
        self.add(self.red)
        offer = self.add(self.red, store=self.other_store)
        self.assertEqual(offer.store_id, self.other_store.pk)

    def test_duplicate_sku_in_one_store_is_rejected(self):
        self.add(self.red, sku="A1")
        with self.assertRaises(CatalogValidationError):
            self.add(self.blue, sku="A1")

    def test_too_long_sku_is_rejected(self):
        with self.assertRaises(CatalogValidationError):
            self.add(self.red, sku="x" * 65)

    def test_inactive_variant_is_rejected(self):
        self.blue.is_active = False
        self.blue.save()
        with self.assertRaises(CatalogValidationError):
            self.add(self.blue)

    def test_inactive_product_is_rejected(self):
        CatalogProduct.objects.filter(pk=self.product.pk).update(is_active=False)
        variant = ProductVariant.objects.get(pk=self.red.pk)
        with self.assertRaises(CatalogValidationError):
            self.add(variant)


class UpdateStoreProductTests(StoreProductTestBase):
    def update(self, offer, store=None, **changes):
        return services.update_store_product(
            actor=self.owner,
            store=store or self.store,
            store_product=offer,
            **changes,
        )

    def test_changes_sku(self):
        offer = self.offer(self.red, sku="A1")
        self.update(offer, sku="B2")
        offer.refresh_from_db()
        self.assertEqual(offer.sku, "B2")

    def test_clears_sku(self):
        offer = self.offer(self.red, sku="A1")
        self.update(offer, sku="")
        offer.refresh_from_db()
        self.assertEqual(offer.sku, "")

    def test_deactivates_and_reactivates(self):
        offer = self.offer(self.red)
        self.update(offer, is_active=False)
        offer.refresh_from_db()
        self.assertFalse(offer.is_active)
        self.update(offer, is_active=True)
        offer.refresh_from_db()
        self.assertTrue(offer.is_active)

    def test_duplicate_sku_is_rejected(self):
        self.offer(self.red, sku="A1")
        second = self.offer(self.blue, sku="B2")
        with self.assertRaises(CatalogValidationError):
            self.update(second, sku="A1")

    def test_keeping_own_sku_is_allowed(self):
        offer = self.offer(self.red, sku="A1")
        self.update(offer, sku="A1")
        offer.refresh_from_db()
        self.assertEqual(offer.sku, "A1")

    def test_other_store_offer_is_not_found(self):
        theirs = self.offer(self.red, store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            self.update(theirs, sku="A1")

    def test_variant_cannot_be_changed(self):
        offer = self.offer(self.red)
        with self.assertRaises(ImmutableFieldError):
            self.update(offer, variant=self.blue)

    def test_reactivating_with_inactive_variant_is_rejected(self):
        offer = self.offer(self.red, is_active=False)
        ProductVariant.objects.filter(pk=self.red.pk).update(is_active=False)
        with self.assertRaises(CatalogValidationError):
            self.update(offer, is_active=True)