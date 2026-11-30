from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import make_category
from apps.catalog.marketplace.search_views import MarketplaceSearchView
from apps.catalog.marketplace.views import THROTTLE_SCOPE, MarketplacePublicView
from apps.catalog.models import CatalogProduct
from apps.stores.models import Store

from .base import MarketplaceTestBase, make_active_store


class MarketplaceSearchTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.url = reverse("marketplace-search")
        # فروشگاه اصلی یک پیشنهاد قابل نمایش دارد
        self.offer()

    def other_store(self, name):
        owner, store = make_active_store()
        Store.objects.filter(pk=store.pk).update(name=name)
        store.refresh_from_db()
        self.offer(store=store)
        return store

    def product_named(self, name, *, category=None, description=""):
        product, _variant = self.listed_product(category=category or make_category())
        CatalogProduct.objects.filter(pk=product.pk).update(
            name=name, description=description
        )
        return product

    def search(self, text):
        response = self.api.get(self.url, {"search": text})
        self.assertEqual(response.status_code, 200)
        return response.data

    def test_search_is_public_and_has_three_sections(self):
        data = self.search("zzzz")

        self.assertEqual(set(data), {"products", "stores", "categories"})
        self.assertEqual(data["products"], {"count": 0, "results": []})
        self.assertEqual(data["stores"], {"count": 0, "results": []})
        self.assertEqual(data["categories"], [])

    def test_blank_or_one_character_search_is_empty_without_queries(self):
        self.product_named("Quasar Phone")
        for text in ("", "   ", "q"):
            with self.subTest(text=text):
                with self.assertNumQueries(0):
                    response = self.api.get(self.url, {"search": text})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["products"]["count"], 0)
                self.assertEqual(response.data["stores"]["count"], 0)
                self.assertEqual(response.data["categories"], [])

    def test_too_long_search_returns_400(self):
        response = self.api.get(self.url, {"search": "x" * 101})
        self.assertEqual(response.status_code, 400)

    def test_products_whose_name_matches_come_first(self):
        in_name = self.product_named("Quasar Phone")
        in_description = self.product_named(
            "Plain Case", description="fits Quasar phones"
        )

        rows = self.search("quasar")["products"]["results"]

        self.assertEqual([row["id"] for row in rows], [in_name.pk, in_description.pk])

    def test_products_are_found_by_description(self):
        match = self.product_named("Plain Case", description="made of Nebula leather")
        self.product_named("Other Case", description="cotton")

        data = self.search("nebula")

        self.assertEqual(data["products"]["count"], 1)
        self.assertEqual(data["products"]["results"][0]["id"], match.pk)

    def test_products_preview_is_limited_but_count_is_total(self):
        for number in range(7):
            self.product_named(f"Nova Item {number}")

        data = self.search("nova")

        self.assertEqual(data["products"]["count"], 7)
        self.assertEqual(len(data["products"]["results"]), 5)

    def test_stores_are_found_by_name_only(self):
        shop = self.other_store("Quasar Shop")
        self.product_named("Quasar Phone")

        data = self.search("quasar")

        self.assertEqual(data["products"]["count"], 1)
        self.assertEqual([row["slug"] for row in data["stores"]["results"]], [shop.slug])
        self.assertEqual(data["stores"]["count"], 1)

    def test_stores_preview_is_limited_but_count_is_total(self):
        for number in range(7):
            self.other_store(f"Nova Shop {number}")

        data = self.search("nova")

        self.assertEqual(data["stores"]["count"], 7)
        self.assertEqual(len(data["stores"]["results"]), 5)

    def test_categories_are_suggested_by_matching_product_count(self):
        phones = make_category(name="Quasar Phones")
        cases = make_category(name="Quasar Cases")
        self.product_named("Quasar One", category=phones)
        self.product_named("Quasar Two", category=cases)
        self.product_named("Quasar Three", category=cases)

        rows = self.search("quasar")["categories"]

        self.assertEqual(
            [(row["id"], row["product_count"]) for row in rows],
            [(cases.pk, 2), (phones.pk, 1)],
        )
        self.assertEqual(set(rows[0]), {"id", "name", "product_count"})

    def test_products_without_visible_offer_are_not_found(self):
        product, _variant = self.listed_product(category=make_category(), offer=False)
        CatalogProduct.objects.filter(pk=product.pk).update(name="Ghost Item")

        data = self.search("ghost")

        self.assertEqual(data["products"]["count"], 0)
        self.assertEqual(data["categories"], [])

    def test_search_uses_a_small_fixed_number_of_queries(self):
        for number in range(3):
            self.product_named(f"Orbit Item {number}")
            self.other_store(f"Orbit Shop {number}")

        with CaptureQueriesContext(connection) as queries:
            response = self.api.get(self.url, {"search": "orbit"})

        self.assertEqual(response.status_code, 200)
        self.assertLessEqual(len(queries), 10)

    def test_search_view_uses_marketplace_read_throttle_scope(self):
        self.assertTrue(issubclass(MarketplaceSearchView, MarketplacePublicView))
        self.assertEqual(MarketplaceSearchView.throttle_scope, THROTTLE_SCOPE)
