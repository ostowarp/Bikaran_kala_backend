from django.test import TestCase

from apps.access.factories import make_user
from apps.catalog.factories import (
    client_for,
    make_brand,
    make_category,
    make_product,
    make_staff,
    make_unit,
)
from apps.catalog.models import CatalogProduct
from apps.catalog.products import services as product_services

LIST = "/api/v1/admin/catalog/products/"
VIEW = "platform.catalog.product.view"
CREATE = "platform.catalog.product.create"
UPDATE = "platform.catalog.product.update"
MODERATE = "platform.catalog.product.moderate"


def _detail(product_id):
    return f"{LIST}{product_id}/"


def _approve(product_id):
    return f"{LIST}{product_id}/approve/"


def _make_draft(name="Alpha", **kw):
    return product_services.create_product(
        actor=make_user(), store=None, name=name, **kw
    )


class ProductCreateApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([CREATE]))

    def test_requires_create_permission(self):
        view_only = client_for(make_staff([VIEW]))
        response = view_only.post(LIST, {"name": "Alpha"}, format="json")
        self.assertEqual(response.status_code, 403)

    def test_creates_draft_product_with_only_name(self):
        response = self.api.post(LIST, {"name": "Alpha"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Alpha")
        self.assertEqual(response.data["status"], CatalogProduct.Status.DRAFT)
        self.assertIsNone(response.data["created_by_store_id"])
        product = CatalogProduct.objects.get(pk=response.data["id"])
        self.assertEqual(product.variants.count(), 1)
        self.assertTrue(product.variants.first().is_default)

    def test_creates_product_with_brand_category_unit(self):
        brand = make_brand()
        category = make_category()
        unit = make_unit()
        payload = {
            "name": "Alpha",
            "brand": brand.id,
            "category": category.id,
            "unit": unit.id,
            "description": "desc",
        }
        response = self.api.post(LIST, payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["brand"], brand.id)
        self.assertEqual(response.data["category"], category.id)
        self.assertEqual(response.data["unit"], unit.id)
        self.assertEqual(response.data["description"], "desc")

    def test_unknown_field_returns_400(self):
        response = self.api.post(
            LIST, {"name": "Alpha", "foo": 1}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_unknown_brand_id_returns_400(self):
        response = self.api.post(
            LIST, {"name": "Alpha", "brand": 999999}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_create_approved_requires_moderate(self):
        category = make_category()
        unit = make_unit()
        payload = {
            "name": "Alpha",
            "category": category.id,
            "unit": unit.id,
            "status": "approved",
        }
        response = self.api.post(LIST, payload, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertFalse(CatalogProduct.objects.exists())

    def test_create_approved_with_moderate_succeeds(self):
        api = client_for(make_staff([CREATE, MODERATE]))
        category = make_category()
        unit = make_unit()
        payload = {
            "name": "Alpha",
            "category": category.id,
            "unit": unit.id,
            "status": "approved",
        }
        response = api.post(LIST, payload, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["status"], CatalogProduct.Status.APPROVED)

    def test_create_approved_without_category_rolls_back(self):
        api = client_for(make_staff([CREATE, MODERATE]))
        response = api.post(
            LIST, {"name": "Alpha", "status": "approved"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(CatalogProduct.objects.exists())


class ProductUpdateApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([UPDATE]))

    def test_requires_update_permission(self):
        product = make_product(name="Alpha")
        view_only = client_for(make_staff([VIEW]))
        response = view_only.patch(
            _detail(product.id), {"name": "Beta"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_updates_name(self):
        product = make_product(name="Alpha")
        response = self.api.patch(
            _detail(product.id), {"name": "Beta"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Beta")

    def test_partial_update_does_not_change_is_active(self):
        product = make_product(name="Alpha", is_active=True)
        response = self.api.patch(
            _detail(product.id), {"name": "Beta"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertTrue(product.is_active)

    def test_unknown_field_returns_400(self):
        product = make_product(name="Alpha")
        response = self.api.patch(
            _detail(product.id), {"foo": 1}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_status_field_returns_400(self):
        product = make_product(name="Alpha")
        response = self.api.patch(
            _detail(product.id), {"status": "approved"}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_update_is_active_requires_moderate(self):
        product = make_product(name="Alpha", is_active=True)
        response = self.api.patch(
            _detail(product.id), {"is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        product.refresh_from_db()
        self.assertTrue(product.is_active)

    def test_update_is_active_with_moderate(self):
        api = client_for(make_staff([UPDATE, MODERATE]))
        product = make_product(name="Alpha", is_active=True)
        response = api.patch(
            _detail(product.id), {"is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertFalse(product.is_active)

    def test_unknown_unit_id_returns_400(self):
        product = make_product(name="Alpha")
        response = self.api.patch(
            _detail(product.id), {"unit": 999999}, format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_missing_product_returns_404(self):
        response = self.api.patch(
            _detail(999999), {"name": "Beta"}, format="json"
        )
        self.assertEqual(response.status_code, 404)


class ProductApproveApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([MODERATE]))

    def test_requires_moderate_permission(self):
        product = _make_draft(
            category=make_category(), unit=make_unit()
        )
        view_only = client_for(make_staff([VIEW]))
        response = view_only.post(_approve(product.id))
        self.assertEqual(response.status_code, 403)

    def test_approves_draft_product(self):
        product = _make_draft(
            category=make_category(), unit=make_unit()
        )
        response = self.api.post(_approve(product.id))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], CatalogProduct.Status.APPROVED)

    def test_approve_without_category_returns_400(self):
        product = _make_draft(unit=make_unit())
        response = self.api.post(_approve(product.id))
        self.assertEqual(response.status_code, 400)

    def test_approve_missing_product_returns_404(self):
        response = self.api.post(_approve(999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(
            response.data["error"]["code"], "catalog_item_not_found"
        )