from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import make_category
from apps.catalog.models import CatalogProduct

from .base import MarketplaceTestBase


class MarketplaceEnglishNameTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.list_url = reverse("marketplace-product-list")
        self.search_url = reverse("marketplace-search")

    def listed(self, name, *, english_name="", description=""):
        product, _variant = self.listed_product(category=make_category())
        CatalogProduct.objects.filter(pk=product.pk).update(
            name=name, english_name=english_name, description=description
        )
        return product

    def found(self, **params):
        response = self.api.get(self.list_url, params)
        self.assertEqual(response.status_code, 200)
        return {row["id"] for row in response.data["results"]}

    def test_card_shows_english_name_or_empty_text(self):
        with_name = self.listed("Item One", english_name="iPhone 15 Pro")
        without = self.listed("Item Two")

        response = self.api.get(self.list_url)

        self.assertEqual(response.status_code, 200)
        rows = {row["id"]: row for row in response.data["results"]}
        self.assertEqual(rows[with_name.pk]["english_name"], "iPhone 15 Pro")
        self.assertEqual(rows[without.pk]["english_name"], "")

    def test_detail_shows_english_name(self):
        product = self.listed("Item One", english_name="Galaxy Ultra")

        response = self.api.get(
            reverse("marketplace-product-detail", args=[product.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["english_name"], "Galaxy Ultra")

    def test_list_search_finds_by_english_name(self):
        match = self.listed("Item One", english_name="Nebula Cover")
        self.listed("Item Two", english_name="Plain Cover")

        self.assertEqual(self.found(search="nebula"), {match.pk})

    def test_terms_can_mix_name_and_english_name(self):
        match = self.listed("Phone Case", english_name="Nebula Cover")

        self.assertEqual(self.found(search="case nebula"), {match.pk})
        self.assertEqual(self.found(search="case missing"), set())

    def test_combined_search_finds_by_english_name_and_suggests_category(self):
        product = self.listed("Item One", english_name="Zephyr Pro")

        response = self.api.get(self.search_url, {"search": "zephyr"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["products"]["count"], 1)
        self.assertEqual(response.data["products"]["results"][0]["id"], product.pk)
        self.assertEqual(
            [row["id"] for row in response.data["categories"]],
            [product.category_id],
        )

    def test_combined_search_ranks_english_name_before_description(self):
        in_english = self.listed("Plain Case", english_name="Quasar Cover")
        in_description = self.listed("Other Case", description="fits Quasar phones")

        response = self.api.get(self.search_url, {"search": "quasar"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["id"] for row in response.data["products"]["results"]],
            [in_english.pk, in_description.pk],
        )

    def test_english_name_of_hidden_product_is_not_searchable(self):
        product, _variant = self.listed_product(category=make_category(), offer=False)
        CatalogProduct.objects.filter(pk=product.pk).update(english_name="Ghost Pro")

        self.assertEqual(self.found(search="ghost"), set())
