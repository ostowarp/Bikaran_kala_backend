from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, ProductVariant, StoreProduct


class StoreProductModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.product = make_product(
            store=cls.store,
            created_by=cls.owner,
            status=CatalogProduct.Status.APPROVED,
        )
        cls.first = make_variant(cls.product, name="Base", is_default=True)
        cls.second = make_variant(cls.product, name="Blue")

    def add_offer(self, variant, **values):
        return StoreProduct.objects.create(
            store=self.store,
            variant=variant,
            created_by=self.owner,
            **values,
        )

    def test_own_draft_can_have_an_active_store_product(self):
        draft = make_product(
            store=self.store,
            created_by=self.owner,
            status=CatalogProduct.Status.DRAFT,
        )
        variant = make_variant(draft, is_default=True)
        offer = self.add_offer(variant)

        self.assertTrue(offer.is_active)
        self.assertEqual(offer.sku, "")
        self.assertEqual(offer.variant_id, variant.pk)
        draft.refresh_from_db()
        self.assertEqual(draft.status, CatalogProduct.Status.DRAFT)

    def test_two_stores_share_one_variant_without_copying_the_catalog(self):
        other_owner, other_store = make_store()
        product_count = CatalogProduct.objects.count()
        variant_count = ProductVariant.objects.count()

        first_offer = self.add_offer(self.first, sku="001")
        second_offer = StoreProduct.objects.create(
            store=other_store,
            variant=self.first,
            sku="001",
            created_by=other_owner,
        )

        self.assertNotEqual(first_offer.pk, second_offer.pk)
        self.assertEqual(first_offer.variant_id, second_offer.variant_id)
        self.assertEqual(StoreProduct.objects.filter(variant=self.first).count(), 2)
        self.assertEqual(CatalogProduct.objects.count(), product_count)
        self.assertEqual(ProductVariant.objects.count(), variant_count)

    def test_same_store_cannot_add_the_variant_again_even_if_inactive(self):
        self.add_offer(self.first, is_active=False)
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.add_offer(self.first)
        self.assertEqual(StoreProduct.objects.filter(store=self.store).count(), 1)

    def test_nonempty_sku_must_be_unique_in_one_store(self):
        self.add_offer(self.first, sku="A-01")
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.add_offer(self.second, sku="A-01")

    def test_two_variants_in_one_store_can_have_blank_sku(self):
        self.add_offer(self.first)
        self.add_offer(self.second)
        self.assertEqual(
            StoreProduct.objects.filter(store=self.store, sku="").count(), 2
        )

    def test_variant_used_by_store_product_is_protected_from_deletion(self):
        self.add_offer(self.first)
        with self.assertRaises(ProtectedError):
            self.first.delete()