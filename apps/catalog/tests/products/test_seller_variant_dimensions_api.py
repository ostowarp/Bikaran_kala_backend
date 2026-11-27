from django.urls import reverse

from apps.catalog.models import CatalogProduct, ProductVariant
from apps.catalog.tests.products.test_seller_variant_api import (
    SellerVariantTestBase,
)

Status = CatalogProduct.Status
FIELDS = ("weight_grams", "length_mm", "width_mm", "height_mm")
BAD_VALUES = [0, -1, 1.5, "abc", True, 1_000_001]


def _create_url(store, product_id):
    return reverse("store-catalog-variant-create", args=[store.pk, product_id])


def _detail_url(store, variant_id):
    return reverse("store-catalog-variant-detail", args=[store.pk, variant_id])


def _row(response, name):
    return next(v for v in response.data["variants"] if v["name"] == name)


class SellerVariantDimensionApiTests(SellerVariantTestBase):
    def post(self, body):
        return self.api.post(
            _create_url(self.store, self.product.pk), body, format="json"
        )

    def patch(self, variant, body, api=None):
        return (api or self.api).patch(
            _detail_url(self.store, variant.pk), body, format="json"
        )

    def stored(self, variant):
        return ProductVariant.objects.get(pk=variant.pk)

    def test_create_with_dimensions_shows_in_detail(self):
        response = self.post(
            {"name": "New", "weight_grams": 350, "length_mm": 160, "height_mm": 8}
        )
        self.assertEqual(response.status_code, 201)
        row = _row(response, "New")
        self.assertEqual(row["weight_grams"], 350)
        self.assertEqual(row["length_mm"], 160)
        self.assertIsNone(row["width_mm"])
        self.assertEqual(row["height_mm"], 8)

    def test_create_without_dimensions_returns_nulls(self):
        response = self.post({"name": "New"})
        self.assertEqual(response.status_code, 201)
        row = _row(response, "New")
        for field in FIELDS:
            self.assertIsNone(row[field])

    def test_create_bad_value_returns_400_and_creates_nothing(self):
        before = self.product.variants.count()
        for value in BAD_VALUES:
            with self.subTest(value=value):
                response = self.post({"name": "New", "weight_grams": value})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.product.variants.count(), before)

    def test_patch_sets_values(self):
        response = self.patch(self.extra, {"weight_grams": 350, "width_mm": 75})
        self.assertEqual(response.status_code, 200)
        row = _row(response, "Extra")
        self.assertEqual(row["weight_grams"], 350)
        self.assertEqual(row["width_mm"], 75)
        self.assertEqual(self.stored(self.extra).weight_grams, 350)

    def test_patch_null_clears_value(self):
        self.patch(self.extra, {"weight_grams": 350})
        response = self.patch(self.extra, {"weight_grams": None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(_row(response, "Extra")["weight_grams"])
        self.assertIsNone(self.stored(self.extra).weight_grams)

    def test_patch_absent_key_keeps_value(self):
        self.patch(self.extra, {"weight_grams": 350})
        response = self.patch(self.extra, {"name": "Renamed"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(_row(response, "Renamed")["weight_grams"], 350)

    def test_patch_bad_value_returns_400_and_keeps_old(self):
        self.patch(self.extra, {"weight_grams": 350})
        for value in BAD_VALUES:
            with self.subTest(value=value):
                response = self.patch(self.extra, {"weight_grams": value})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.stored(self.extra).weight_grams, 350)

    def test_patch_after_approval_returns_403(self):
        product = self.mine(Status.APPROVED)
        variant = product.variants.get(is_default=True)
        response = self.patch(variant, {"weight_grams": 350})
        self.assertEqual(response.status_code, 403)
        self.assertIsNone(self.stored(variant).weight_grams)

    def test_other_store_variant_returns_404(self):
        variant = self.other(Status.DRAFT).variants.get(is_default=True)
        response = self.patch(variant, {"weight_grams": 350})
        self.assertEqual(response.status_code, 404)
        self.assertIsNone(self.stored(variant).weight_grams)

    def test_every_variant_in_detail_has_dimension_keys(self):
        response = self.post({"name": "New"})
        for row in response.data["variants"]:
            for field in FIELDS:
                self.assertIn(field, row)