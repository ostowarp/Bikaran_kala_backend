from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import (
    make_brand,
    make_category,
    make_product,
    make_variant,
)

from .base import MISSING_ID, MarketplaceTestBase, Status

ROW_FIELDS = {"id", "name", "slug", "logo", "product_count"}


class MarketplaceFilterOptionsApiTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.url = reverse("marketplace-filters")

    def make_listed(self, *, brand=None, category=None, offer=True):
        product = make_product(
            store=self.store,
            created_by=self.owner,
            status=Status.APPROVED,
            brand=brand,
            category=category,
        )
        variant = make_variant(product, name="V", is_default=True)
        if offer:
            self.offer(variant)
        return variant

    def brands(self, **params):
        response = self.api.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return response.data["brands"]

    def test_is_public_and_returns_brand_options(self):
        brand = make_brand()
        self.make_listed(brand=brand)
        response = self.api.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"brands", "attributes"})
        self.assertEqual(len(response.data["brands"]), 1)
        row = response.data["brands"][0]
        self.assertEqual(set(row), ROW_FIELDS)
        self.assertEqual(row["id"], brand.pk)
        self.assertEqual(row["product_count"], 1)

    def test_counts_and_sort_order(self):
        beta = make_brand(name="Beta")
        alpha = make_brand(name="Alpha")
        self.make_listed(brand=beta)
        self.make_listed(brand=beta)
        self.make_listed(brand=alpha)
        rows = self.brands()
        self.assertEqual(
            [(row["name"], row["product_count"]) for row in rows],
            [("Alpha", 1), ("Beta", 2)],
        )

    def test_category_filter_includes_descendants(self):
        parent = make_category()
        child = make_category(parent=parent)
        inside, outside = make_brand(), make_brand()
        self.make_listed(brand=inside, category=child)
        self.make_listed(brand=outside, category=make_category())
        rows = self.brands(category_id=parent.pk)
        self.assertEqual([row["id"] for row in rows], [inside.pk])

    def test_unknown_category_gives_empty_brands(self):
        self.make_listed(brand=make_brand())
        self.assertEqual(self.brands(category_id=MISSING_ID), [])

    def test_empty_category_id_is_ignored(self):
        self.make_listed(brand=make_brand())
        self.assertEqual(len(self.brands(category_id="")), 1)

    def test_non_numeric_category_id_is_rejected(self):
        response = self.api.get(self.url, {"category_id": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_inactive_brand_and_hidden_products_are_not_listed(self):
        self.make_listed(brand=make_brand(is_active=False))
        self.make_listed(brand=make_brand(), offer=False)
        self.assertEqual(self.brands(), [])

    def test_logo_is_a_url_or_none(self):
        with_logo = make_brand(name="A", logo="brands/logos/a.png")
        without_logo = make_brand(name="B")
        self.make_listed(brand=with_logo)
        self.make_listed(brand=without_logo)
        first, second = self.brands()
        self.assertTrue(first["logo"].endswith("brands/logos/a.png"))
        self.assertIsNone(second["logo"])

    def test_only_get_is_allowed(self):
        response = self.api.post(self.url, {}, format="json")
        self.assertEqual(response.status_code, 405)