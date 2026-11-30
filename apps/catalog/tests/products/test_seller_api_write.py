from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import (
    client_for,
    make_brand,
    make_category,
    make_product,
    make_unit,
)
from apps.catalog.models import CatalogProduct, ProductVariant

Status = CatalogProduct.Status

DETAIL_FIELDS = {
    "id", "name", "english_name", "brand", "brand_name",
    "category", "category_name",
    "unit", "unit_name", "description", "is_active", "status",
    "created_at", "updated_at", "is_mine", "can_edit",
    "variants", "spec_values", "barcodes", "images",
}


def _list_url(store):
    return reverse("store-catalog-product-list", args=[store.pk])


def _detail_url(store, product_id):
    return reverse("store-catalog-product-detail", args=[store.pk, product_id])


def _other_store_product(**kwargs):
    other_owner, other_store = make_store()
    return make_product(store=other_store, created_by=other_owner, **kwargs)


class SellerProductWriteAccessTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.product = make_product(
            name="Mine",
            store=self.store,
            created_by=self.owner,
            status=Status.DRAFT,
        )
        self.create_url = _list_url(self.store)
        self.update_url = _detail_url(self.store, self.product.pk)

    def _post(self, api):
        return api.post(self.create_url, {"name": "New"}, format="json")

    def _patch(self, api):
        return api.patch(self.update_url, {"name": "Changed"}, format="json")

    def _assert_unchanged(self):
        self.assertEqual(CatalogProduct.objects.count(), 1)
        self.product.refresh_from_db()
        self.assertEqual(self.product.name, "Mine")

    def test_anonymous_cannot_create(self):
        response = self._post(APIClient())
        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(CatalogProduct.objects.count(), 1)

    def test_anonymous_cannot_update(self):
        response = self._patch(APIClient())
        self.assertIn(response.status_code, (401, 403))
        self._assert_unchanged()

    def test_stranger_gets_404_on_create(self):
        response = self._post(client_for(make_user()))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(CatalogProduct.objects.count(), 1)

    def test_stranger_gets_404_on_update(self):
        response = self._patch(client_for(make_user()))
        self.assertEqual(response.status_code, 404)
        self._assert_unchanged()

    def test_view_only_member_gets_403_on_create(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        response = self._post(client_for(viewer))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CatalogProduct.objects.count(), 1)

    def test_view_only_member_gets_403_on_update(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        response = self._patch(client_for(viewer))
        self.assertEqual(response.status_code, 403)
        self._assert_unchanged()

    def test_create_only_member_cannot_update(self):
        creator, _ = add_member(self.store, {"products.product.create"})
        response = self._patch(client_for(creator))
        self.assertEqual(response.status_code, 403)
        self._assert_unchanged()

    def test_update_only_member_cannot_create(self):
        editor, _ = add_member(self.store, {"products.product.update"})
        response = self._post(client_for(editor))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(CatalogProduct.objects.count(), 1)

    def test_member_without_permission_gets_403_on_both(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        api = client_for(member)
        self.assertEqual(self._post(api).status_code, 403)
        self.assertEqual(self._patch(api).status_code, 403)
        self._assert_unchanged()


class SellerProductCreateTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)
        self.url = _list_url(self.store)

    def _post(self, data):
        return self.api.post(self.url, data, format="json")

    def test_owner_creates_draft_product(self):
        response = self._post({"name": "Phone"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "Phone")
        self.assertEqual(response.data["status"], Status.DRAFT)
        self.assertIs(response.data["is_mine"], True)
        self.assertIs(response.data["can_edit"], True)

    def test_created_product_is_saved_for_store_and_creator(self):
        response = self._post({"name": "Phone"})
        product = CatalogProduct.objects.get(pk=response.data["id"])
        self.assertEqual(product.created_by_store, self.store)
        self.assertEqual(product.created_by, self.owner)
        self.assertEqual(product.status, Status.DRAFT)
        self.assertEqual(product.description, "")
        self.assertIsNone(product.brand)

    def test_response_is_detail_with_is_mine_and_can_edit(self):
        response = self._post({"name": "Phone"})
        self.assertEqual(set(response.data), DETAIL_FIELDS)

    def test_creates_default_variant(self):
        response = self._post({"name": "Phone"})
        variants = ProductVariant.objects.filter(product_id=response.data["id"])
        self.assertEqual(variants.count(), 1)
        self.assertTrue(variants.get().is_default)

    def test_name_is_required(self):
        response = self._post({})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_blank_name_returns_400(self):
        response = self._post({"name": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_status_in_body_is_rejected(self):
        response = self._post({"name": "Phone", "status": Status.APPROVED})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_is_active_in_body_is_rejected(self):
        response = self._post({"name": "Phone", "is_active": True})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_unknown_field_is_rejected(self):
        response = self._post(
            {"name": "Phone", "created_by_store": self.store.pk}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_optional_brand_category_unit_are_saved(self):
        brand = make_brand()
        category = make_category()
        unit = make_unit()
        response = self._post({
            "name": "Phone",
            "brand": brand.pk,
            "category": category.pk,
            "unit": unit.pk,
            "description": "Good phone",
        })
        self.assertEqual(response.status_code, 201)
        product = CatalogProduct.objects.get(pk=response.data["id"])
        self.assertEqual(product.brand, brand)
        self.assertEqual(product.category, category)
        self.assertEqual(product.unit, unit)
        self.assertEqual(product.description, "Good phone")
        self.assertEqual(response.data["brand_name"], brand.name)

    def test_unit_defaults_from_category(self):
        unit = make_unit()
        category = make_category()
        category.default_unit = unit
        category.save()
        response = self._post({"name": "Phone", "category": category.pk})
        self.assertEqual(response.status_code, 201)
        product = CatalogProduct.objects.get(pk=response.data["id"])
        self.assertEqual(product.unit, unit)

    def test_unknown_brand_id_returns_400(self):
        response = self._post({"name": "Phone", "brand": 999999})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_inactive_brand_returns_400(self):
        brand = make_brand()
        brand.is_active = False
        brand.save()
        response = self._post({"name": "Phone", "brand": brand.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_parent_category_returns_400(self):
        parent = make_category()
        make_category(parent=parent)
        response = self._post({"name": "Phone", "category": parent.pk})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_created_product_is_hidden_from_other_store(self):
        response = self._post({"name": "Phone"})
        other_owner, other_store = make_store()
        detail = client_for(other_owner).get(
            _detail_url(other_store, response.data["id"])
        )
        self.assertEqual(detail.status_code, 404)

    def test_member_with_create_permission_creates_product(self):
        creator, _ = add_member(self.store, {"products.product.create"})
        response = client_for(creator).post(
            self.url, {"name": "Phone"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        product = CatalogProduct.objects.get(pk=response.data["id"])
        self.assertEqual(product.created_by, creator)
        self.assertEqual(product.created_by_store, self.store)


class SellerProductUpdateTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)
        self.draft = self._mine(name="Draft", status=Status.DRAFT, description="Old")

    def _mine(self, **kwargs):
        return make_product(store=self.store, created_by=self.owner, **kwargs)

    def _patch(self, product, data):
        url = _detail_url(self.store, product.pk)
        return self.api.patch(url, data, format="json")

    def _reload(self, product):
        product.refresh_from_db()
        return product

    def test_owner_updates_name_of_draft(self):
        response = self._patch(self.draft, {"name": "Renamed"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Renamed")
        self.assertEqual(self._reload(self.draft).name, "Renamed")

    def test_update_is_partial(self):
        response = self._patch(self.draft, {"description": "New"})
        self.assertEqual(response.status_code, 200)
        product = self._reload(self.draft)
        self.assertEqual(product.name, "Draft")
        self.assertEqual(product.description, "New")

    def test_owner_can_update_rejected_product(self):
        rejected = self._mine(name="Rejected", status=Status.REJECTED)
        response = self._patch(rejected, {"name": "Fixed"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._reload(rejected).name, "Fixed")

    def test_rejected_stays_rejected_after_edit(self):
        rejected = self._mine(name="Rejected", status=Status.REJECTED)
        response = self._patch(rejected, {"name": "Fixed"})
        self.assertEqual(response.data["status"], Status.REJECTED)
        self.assertEqual(self._reload(rejected).status, Status.REJECTED)

    def test_empty_body_is_ok(self):
        response = self._patch(self.draft, {})
        self.assertEqual(response.status_code, 200)

    def test_description_can_be_cleared(self):
        response = self._patch(self.draft, {"description": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self._reload(self.draft).description, "")

    def test_brand_category_unit_can_be_changed(self):
        brand = make_brand()
        category = make_category()
        unit = make_unit()
        response = self._patch(self.draft, {
            "brand": brand.pk,
            "category": category.pk,
            "unit": unit.pk,
        })
        self.assertEqual(response.status_code, 200)
        product = self._reload(self.draft)
        self.assertEqual(product.brand, brand)
        self.assertEqual(product.category, category)
        self.assertEqual(product.unit, unit)

    def test_response_is_detail_with_is_mine_and_can_edit(self):
        response = self._patch(self.draft, {"name": "Renamed"})
        self.assertEqual(set(response.data), DETAIL_FIELDS)
        self.assertIs(response.data["is_mine"], True)
        self.assertIs(response.data["can_edit"], True)

    def test_pending_product_returns_403(self):
        pending = self._mine(name="Pending", status=Status.PENDING)
        response = self._patch(pending, {"name": "Changed"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._reload(pending).name, "Pending")

    def test_own_approved_product_returns_403(self):
        approved = self._mine(name="Live", status=Status.APPROVED, is_active=True)
        response = self._patch(approved, {"name": "Changed"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._reload(approved).name, "Live")

    def test_other_store_approved_product_returns_403(self):
        other = _other_store_product(
            name="Public", status=Status.APPROVED, is_active=True
        )
        response = self._patch(other, {"name": "Hacked"})
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._reload(other).name, "Public")

    def test_other_store_draft_returns_404(self):
        other = _other_store_product(name="Secret", status=Status.DRAFT)
        response = self._patch(other, {"name": "Hacked"})
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self._reload(other).name, "Secret")

    def test_admin_draft_returns_404(self):
        admin_draft = make_product(name="Admin", status=Status.DRAFT)
        response = self._patch(admin_draft, {"name": "Hacked"})
        self.assertEqual(response.status_code, 404)

    def test_missing_product_returns_404(self):
        url = _detail_url(self.store, 999999)
        response = self.api.patch(url, {"name": "X"}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_status_in_body_is_rejected(self):
        response = self._patch(self.draft, {"status": Status.APPROVED})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._reload(self.draft).status, Status.DRAFT)

    def test_is_active_in_body_is_rejected(self):
        original = self.draft.is_active
        response = self._patch(self.draft, {"is_active": not original})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._reload(self.draft).is_active, original)

    def test_unknown_field_is_rejected(self):
        response = self._patch(
            self.draft, {"name": "Changed", "unknown_field": "x"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._reload(self.draft).name, "Draft")

    def test_blank_name_returns_400(self):
        response = self._patch(self.draft, {"name": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._reload(self.draft).name, "Draft")

    def test_unknown_brand_id_returns_400(self):
        response = self._patch(self.draft, {"brand": 999999})
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self._reload(self.draft).brand)

    def test_inactive_brand_returns_400(self):
        brand = make_brand()
        brand.is_active = False
        brand.save()
        response = self._patch(self.draft, {"brand": brand.pk})
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self._reload(self.draft).brand)

    def test_parent_category_returns_400(self):
        parent = make_category()
        make_category(parent=parent)
        response = self._patch(self.draft, {"category": parent.pk})
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(self._reload(self.draft).category)