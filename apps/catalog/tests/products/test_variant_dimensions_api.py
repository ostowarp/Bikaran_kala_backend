from django.test import TestCase

from apps.catalog.factories import client_for, make_staff
from apps.catalog.models import CatalogProduct, ProductVariant
from apps.catalog.products import services as product_services
from apps.access.factories import make_user

PRODUCTS = "/api/v1/admin/catalog/products/"
VARIANTS = "/api/v1/admin/catalog/variants/"
UPDATE = "platform.catalog.product.update"
VIEW = "platform.catalog.product.view"
FIELDS = ("weight_grams", "length_mm", "width_mm", "height_mm")
BAD_VALUES = [0, -1, 1.5, "abc", True, 1_000_001]


def _create_url(product_id):
    return f"{PRODUCTS}{product_id}/variants/"


def _detail_url(variant_id):
    return f"{VARIANTS}{variant_id}/"


class AdminVariantDimensionTestBase(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))
        self.product = product_services.create_product(
            actor=make_user(), store=None, name="Alpha"
        )
        self.default = self.product.variants.get(is_default=True)

    def stored(self, variant):
        return ProductVariant.objects.get(pk=variant.pk)


class AdminCreateDimensionApiTests(AdminVariantDimensionTestBase):
    def post(self, body):
        return self.api.post(_create_url(self.product.pk), body, format="json")

    def test_create_without_dimensions_returns_nulls(self):
        response = self.post({"name": "Red"})
        self.assertEqual(response.status_code, 201)
        for field in FIELDS:
            self.assertIn(field, response.data)
            self.assertIsNone(response.data[field])

    def test_create_with_dimensions_returns_values(self):
        response = self.post(
            {
                "name": "Red",
                "weight_grams": 350,
                "length_mm": 160,
                "width_mm": 75,
                "height_mm": 8,
            }
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["weight_grams"], 350)
        self.assertEqual(response.data["length_mm"], 160)
        self.assertEqual(response.data["width_mm"], 75)
        self.assertEqual(response.data["height_mm"], 8)
        saved = ProductVariant.objects.get(pk=response.data["id"])
        self.assertEqual(saved.weight_grams, 350)
        self.assertEqual(saved.height_mm, 8)

    def test_create_bad_value_returns_400_and_creates_nothing(self):
        for value in BAD_VALUES:
            with self.subTest(value=value):
                response = self.post({"name": "Red", "weight_grams": value})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.product.variants.count(), 1)

    def test_dimensions_alone_return_400(self):
        response = self.post({"weight_grams": 350})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.product.variants.count(), 1)

    def test_create_with_null_dimension_is_accepted(self):
        response = self.post({"name": "Red", "width_mm": None})
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["width_mm"])


class AdminPatchDimensionApiTests(AdminVariantDimensionTestBase):
    def patch(self, body, api=None):
        return (api or self.api).patch(
            _detail_url(self.default.pk), body, format="json"
        )

    def test_patch_sets_values(self):
        response = self.patch({"weight_grams": 350, "length_mm": 160})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["weight_grams"], 350)
        self.assertEqual(response.data["length_mm"], 160)
        self.assertIsNone(response.data["width_mm"])
        self.assertEqual(self.stored(self.default).weight_grams, 350)

    def test_patch_null_clears_value(self):
        self.patch({"weight_grams": 350})
        response = self.patch({"weight_grams": None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["weight_grams"])
        self.assertIsNone(self.stored(self.default).weight_grams)

    def test_patch_absent_key_keeps_value(self):
        self.patch({"weight_grams": 350})
        response = self.patch({"name": "New name"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["weight_grams"], 350)
        self.assertEqual(self.stored(self.default).weight_grams, 350)

    def test_patch_bad_value_returns_400_and_keeps_old(self):
        self.patch({"weight_grams": 350})
        for value in BAD_VALUES:
            with self.subTest(value=value):
                response = self.patch({"weight_grams": value})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.stored(self.default).weight_grams, 350)

    def test_admin_can_patch_after_approval(self):
        CatalogProduct.objects.filter(pk=self.product.pk).update(
            status=CatalogProduct.Status.APPROVED
        )
        response = self.patch({"height_mm": 8})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.stored(self.default).height_mm, 8)

    def test_view_only_staff_gets_403(self):
        viewer = client_for(make_staff([VIEW]))
        response = self.patch({"weight_grams": 350}, api=viewer)
        self.assertEqual(response.status_code, 403)
        self.assertIsNone(self.stored(self.default).weight_grams)