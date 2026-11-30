from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import make_brand, make_category
from apps.catalog.models import CatalogProduct

from .base import MarketplaceTestBase


class MarketplaceProductSearchFieldsTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.url = reverse("marketplace-product-list")

    def listed(self, name, *, description="", brand=None, category=None):
        product, _variant = self.listed_product(category=category or make_category())
        CatalogProduct.objects.filter(pk=product.pk).update(
            name=name, description=description, brand=brand
        )
        return product.pk

    def found(self, **params):
        response = self.api.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return {row["id"] for row in response.data["results"]}

    def test_search_matches_description_ignoring_case(self):
        match = self.listed("Plain Bag", description="Made of waterproof leather")
        self.listed("Other Bag", description="Cotton only")

        self.assertEqual(self.found(search="LEATHER"), {match})

    def test_search_matches_brand_name(self):
        brand = make_brand(name="Zeta Works")
        match = self.listed("Item One", brand=brand)
        self.listed("Item Two")

        self.assertEqual(self.found(search="zeta"), {match})

    def test_search_matches_category_name(self):
        category = make_category(name="Smart Phones")
        match = self.listed("Item One", category=category)
        self.listed("Item Two")

        self.assertEqual(self.found(search="phones"), {match})

    def test_terms_can_match_different_fields_but_all_must_match(self):
        brand = make_brand(name="Zeta Works")
        match = self.listed("Phone X", brand=brand)

        self.assertEqual(self.found(search="zeta phone"), {match})
        self.assertEqual(self.found(search="zeta tablet"), set())

    def test_inactive_brand_stays_hidden_when_searching_by_brand(self):
        brand = make_brand(name="Hidden Brand", is_active=False)
        self.listed("Item One", brand=brand)

        self.assertEqual(self.found(search="hidden brand"), set())
