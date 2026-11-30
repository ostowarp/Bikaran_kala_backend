from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import make_product, make_variant
from apps.catalog.marketplace.selectors import visible_offers
from apps.catalog.marketplace.store_views import MarketplaceStoreListView
from apps.catalog.marketplace.views import THROTTLE_SCOPE, MarketplacePublicView
from apps.catalog.models import Brand, CatalogProduct
from apps.sellers.models import Seller, SellerStatus
from apps.stores.models import BusinessCategory, Store, StoreStatus

from .base import MISSING_ID, MarketplaceTestBase, Status, make_active_store

CARD_FIELDS = {
    "name",
    "slug",
    "logo",
    "description",
    "business_category",
    "product_count",
}


class MarketplaceStoreListTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.url = reverse("marketplace-store-list")
        # فروشگاه اصلی یک پیشنهاد قابل نمایش دارد
        self.offer()

    def other_store(self, name, *, with_offer=True, **offer_values):
        owner, store = make_active_store()
        Store.objects.filter(pk=store.pk).update(name=name)
        store.refresh_from_db()
        if with_offer:
            self.offer(store=store, **offer_values)
        return store

    def rename(self, store, name):
        Store.objects.filter(pk=store.pk).update(name=name)

    def get(self, **params):
        return self.api.get(self.url, params)

    def slugs(self, **params):
        response = self.get(**params)
        self.assertEqual(response.status_code, 200)
        return [row["slug"] for row in response.data["results"]]

    def test_list_is_public_and_returns_paginated_cards(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(set(row), CARD_FIELDS)
        self.assertEqual(row["slug"], self.store.slug)
        self.assertEqual(row["product_count"], 1)

    def test_card_fields_do_not_leak_private_data(self):
        Store.objects.filter(pk=self.store.pk).update(
            address="Secret Street 12", phone_number="09120000000"
        )
        body = self.get().content.decode()
        self.assertNotIn("Secret Street 12", body)
        self.assertNotIn("09120000000", body)

    def test_logo_is_null_without_file(self):
        self.assertIsNone(self.get().data["results"][0]["logo"])

    def test_logo_is_returned_as_media_path(self):
        Store.objects.filter(pk=self.store.pk).update(logo="stores/logos/shop.png")
        logo = self.get().data["results"][0]["logo"]
        self.assertTrue(logo.startswith("/media/stores/logos/"))

    def test_business_category_is_id_and_name(self):
        category = BusinessCategory.objects.get(slug="grocery")
        Store.objects.filter(pk=self.store.pk).update(business_category=category)
        row = self.get().data["results"][0]
        self.assertEqual(
            dict(row["business_category"]),
            {"id": category.pk, "name": category.name},
        )

    def test_business_category_is_null_when_missing(self):
        self.assertIsNone(self.get().data["results"][0]["business_category"])

    def test_store_without_offers_is_not_listed(self):
        other = self.other_store("Empty", with_offer=False)
        slugs = self.slugs()
        self.assertEqual(slugs, [self.store.slug])
        self.assertNotIn(other.slug, slugs)

    def test_offline_offer_does_not_list_store(self):
        other = self.other_store("Offline", online_enabled=False)
        self.assertNotIn(other.slug, self.slugs())

    def test_offer_without_price_does_not_list_store(self):
        other = self.other_store("NoPrice", price=None)
        self.assertNotIn(other.slug, self.slugs())

    def test_pending_store_is_not_listed(self):
        other = self.other_store("Pending")
        Store.objects.filter(pk=other.pk).update(status=StoreStatus.PENDING)
        self.assertNotIn(other.slug, self.slugs())

    def test_suspended_seller_is_not_listed(self):
        other = self.other_store("Suspended")
        Seller.objects.filter(pk=other.seller_id).update(status=SellerStatus.SUSPENDED)
        self.assertNotIn(other.slug, self.slugs())

    def test_store_with_only_hidden_brand_product_is_not_listed(self):
        owner, other = make_active_store()
        product = make_product(store=other, created_by=owner, status=Status.APPROVED)
        variant = make_variant(product, name="V", is_default=True)
        brand = Brand.objects.create(name="Hidden", slug="hidden", is_active=False)
        CatalogProduct.objects.filter(pk=product.pk).update(brand=brand)
        self.offer(variant, store=other)
        # پیشنهاد در visible_offers هست، ولی کالا در صفحهٔ بازارگاه دیده نمی‌شود
        self.assertTrue(visible_offers().filter(store=other).exists())
        slugs = self.slugs()
        self.assertNotIn(other.slug, slugs)
        self.assertIn(self.store.slug, slugs)

    def test_product_count_counts_distinct_products(self):
        second_variant = make_variant(self.product, name="Blue", is_default=False)
        self.offer(second_variant)
        self.assertEqual(self.get().data["results"][0]["product_count"], 1)
        self.listed_product()
        self.assertEqual(self.get().data["results"][0]["product_count"], 2)

    def test_filter_by_business_category(self):
        grocery = BusinessCategory.objects.get(slug="grocery")
        clothing = BusinessCategory.objects.get(slug="clothing")
        other = self.other_store("Clothes")
        Store.objects.filter(pk=self.store.pk).update(business_category=grocery)
        Store.objects.filter(pk=other.pk).update(business_category=clothing)
        self.assertEqual(
            self.slugs(business_category_id=grocery.pk), [self.store.slug]
        )
        self.assertEqual(self.slugs(business_category_id=clothing.pk), [other.slug])

    def test_filter_by_unknown_business_category_returns_empty(self):
        self.assertEqual(self.slugs(business_category_id=MISSING_ID), [])

    def test_invalid_business_category_id_returns_400(self):
        self.assertEqual(self.get(business_category_id="abc").status_code, 400)

    def test_search_by_name(self):
        other = self.other_store("Beta Mart")
        self.rename(self.store, "Alpha Shop")
        self.assertEqual(self.slugs(search="ALPHA"), [self.store.slug])
        self.assertEqual(self.slugs(search="mart beta"), [other.slug])
        self.assertEqual(self.slugs(search="gamma"), [])

    def test_too_long_search_returns_400(self):
        self.assertEqual(self.get(search="x" * 101).status_code, 400)

    def test_default_sort_is_newest_first(self):
        other = self.other_store("Newer")
        expected = [other.slug, self.store.slug]
        self.assertEqual(self.slugs(), expected)
        self.assertEqual(self.slugs(sort="newest"), expected)

    def test_sort_by_name(self):
        other = self.other_store("A Store")
        self.rename(self.store, "B Store")
        self.assertEqual(self.slugs(sort="name"), [other.slug, self.store.slug])

    def test_sort_by_most_products(self):
        other = self.other_store("Small")
        self.listed_product()
        # newest به تنهایی فروشگاه کوچک را اول می‌آورد
        self.assertEqual(self.slugs(), [other.slug, self.store.slug])
        self.assertEqual(
            self.slugs(sort="most_products"), [self.store.slug, other.slug]
        )

    def test_invalid_sort_returns_400(self):
        self.assertEqual(self.get(sort="bad").status_code, 400)

    def test_page_size_limits_results(self):
        self.other_store("Second")
        response = self.get(page_size=1)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 2)
        self.assertEqual(len(response.data["results"]), 1)

    def test_public_page_still_opens_for_store_without_offers(self):
        other = self.other_store("Empty", with_offer=False)
        response = self.api.get(reverse("store-public-detail", args=[other.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(other.slug, self.slugs())

    def test_view_uses_marketplace_throttle_scope(self):
        self.assertTrue(issubclass(MarketplaceStoreListView, MarketplacePublicView))
        self.assertEqual(MarketplaceStoreListView.throttle_scope, THROTTLE_SCOPE)
