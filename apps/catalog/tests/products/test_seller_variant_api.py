from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import (
    client_for,
    make_attribute,
    make_category,
    make_option,
    make_product,
    make_variant,
)
from apps.catalog.models import Attribute, CatalogProduct, CategoryAttribute

TYPES = Attribute.ValueType
Status = CatalogProduct.Status
Role = CategoryAttribute.Role
MISSING_ID = 999999


def _create_url(store, product_id):
    return reverse("store-catalog-variant-create", args=[store.pk, product_id])


def _detail_url(store, variant_id):
    return reverse("store-catalog-variant-detail", args=[store.pk, variant_id])


def _options_url(store, variant_id):
    return reverse("store-catalog-variant-options", args=[store.pk, variant_id])


def _default_url(store, variant_id):
    return reverse("store-catalog-variant-set-default", args=[store.pk, variant_id])


class SellerVariantTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.category = make_category()
        self.color = make_attribute(value_type=TYPES.SELECT)
        self.red = make_option(self.color, label="Red")
        self.blue = make_option(self.color, label="Blue")
        self.weight = make_attribute(value_type=TYPES.SELECT)
        self.heavy = make_option(self.weight, label="Heavy")
        CategoryAttribute.objects.create(
            category=self.category, attribute=self.color, role=Role.VARIANT
        )
        CategoryAttribute.objects.create(
            category=self.category, attribute=self.weight, role=Role.SPEC
        )
        self.product = self.mine(Status.DRAFT)
        self.default = self.product.variants.get(is_default=True)
        self.extra = make_variant(self.product, name="Extra")
        self.api = client_for(self.owner)

    def mine(self, status):
        product = make_product(
            store=self.store,
            created_by=self.owner,
            category=self.category,
            status=status,
        )
        make_variant(product, name="Base", is_default=True)
        return product

    def other(self, status):
        other_owner, other_store = make_store()
        product = make_product(
            store=other_store,
            created_by=other_owner,
            category=self.category,
            status=status,
        )
        make_variant(product, name="Base", is_default=True)
        return product

    def calls(self):
        """هر چهار endpoint روی کالای پیش‌نویس خود فروشگاه."""
        return [
            ("post", _create_url(self.store, self.product.pk), {"name": "New"}),
            ("patch", _detail_url(self.store, self.extra.pk), {"name": "Changed"}),
            ("put", _options_url(self.store, self.extra.pk), {"options": {}}),
            ("post", _default_url(self.store, self.extra.pk), None),
        ]

    def send(self, api, call):
        method, url, body = call
        return getattr(api, method)(url, body, format="json")

    def names(self, response):
        return [item["name"] for item in response.data["variants"]]

    def code(self, response):
        return response.data["error"]["code"]


class SellerVariantAccessTests(SellerVariantTestBase):
    def test_anonymous_is_rejected(self):
        for call in self.calls():
            with self.subTest(url=call[1]):
                response = self.send(APIClient(), call)
                self.assertIn(response.status_code, (401, 403))

    def test_stranger_gets_404(self):
        api = client_for(make_user())
        for call in self.calls():
            with self.subTest(url=call[1]):
                self.assertEqual(self.send(api, call).status_code, 404)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        api = client_for(member)
        for call in self.calls():
            with self.subTest(url=call[1]):
                self.assertEqual(self.send(api, call).status_code, 403)

    def test_view_only_member_gets_403(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        api = client_for(viewer)
        for call in self.calls():
            with self.subTest(url=call[1]):
                self.assertEqual(self.send(api, call).status_code, 403)


class SellerVariantCreateTests(SellerVariantTestBase):
    def url(self, product=None):
        return _create_url(self.store, (product or self.product).pk)

    def test_create_with_name_returns_201_and_product_detail(self):
        response = self.api.post(self.url(), {"name": "Green"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["id"], self.product.pk)
        self.assertEqual(len(response.data["variants"]), 3)
        self.assertIn("Green", self.names(response))

    def test_create_with_options_saves_them(self):
        body = {"options": {str(self.color.pk): self.red.pk}}
        response = self.api.post(self.url(), body, format="json")
        self.assertEqual(response.status_code, 201)
        created = self.product.variants.exclude(
            pk__in=[self.default.pk, self.extra.pk]
        ).get()
        self.assertEqual(created.option_values.count(), 1)

    def test_create_without_name_and_options_returns_400(self):
        response = self.api.post(self.url(), {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_create_with_unknown_field_returns_400(self):
        body = {"name": "Green", "price": 5}
        response = self.api.post(self.url(), body, format="json")
        self.assertEqual(response.status_code, 400)

    def test_create_on_rejected_product_works(self):
        product = self.mine(Status.REJECTED)
        response = self.api.post(self.url(product), {"name": "Green"}, format="json")
        self.assertEqual(response.status_code, 201)

    def test_create_on_own_approved_product_returns_403(self):
        product = self.mine(Status.APPROVED)
        response = self.api.post(self.url(product), {"name": "Green"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_create_on_other_store_approved_product_returns_403(self):
        product = self.other(Status.APPROVED)
        response = self.api.post(self.url(product), {"name": "Green"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_create_on_other_store_draft_product_returns_404(self):
        product = self.other(Status.DRAFT)
        response = self.api.post(self.url(product), {"name": "Green"}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_create_with_non_variant_attribute_returns_400(self):
        body = {"options": {str(self.weight.pk): self.heavy.pk}}
        response = self.api.post(self.url(), body, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.code(response), "catalog_validation_error")

    def test_create_with_duplicate_combination_returns_400(self):
        body = {"options": {str(self.color.pk): self.red.pk}}
        first = self.api.post(self.url(), body, format="json")
        self.assertEqual(first.status_code, 201)
        second = self.api.post(self.url(), body, format="json")
        self.assertEqual(second.status_code, 400)
        self.assertEqual(self.code(second), "catalog_validation_error")

    def test_response_hides_creator_fields(self):
        response = self.api.post(self.url(), {"name": "Green"}, format="json")
        self.assertNotIn("created_by", response.data)
        self.assertNotIn("created_by_store_id", response.data)
        self.assertTrue(response.data["is_mine"])
        self.assertTrue(response.data["can_edit"])


class SellerVariantUpdateTests(SellerVariantTestBase):
    def test_patch_name_returns_product_detail(self):
        url = _detail_url(self.store, self.extra.pk)
        response = self.api.patch(url, {"name": "Blue"}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.product.pk)
        self.extra.refresh_from_db()
        self.assertEqual(self.extra.name, "Blue")

    def test_patch_deactivates_non_default_variant(self):
        url = _detail_url(self.store, self.extra.pk)
        response = self.api.patch(url, {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 200)
        self.extra.refresh_from_db()
        self.assertFalse(self.extra.is_active)

    def test_patch_deactivating_default_variant_returns_400(self):
        url = _detail_url(self.store, self.default.pk)
        response = self.api.patch(url, {"is_active": False}, format="json")
        self.assertEqual(response.status_code, 400)
        self.default.refresh_from_db()
        self.assertTrue(self.default.is_active)

    def test_patch_is_default_field_returns_400(self):
        url = _detail_url(self.store, self.extra.pk)
        response = self.api.patch(url, {"is_default": True}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_patch_variant_of_other_store_approved_product_returns_403(self):
        variant = self.other(Status.APPROVED).variants.get()
        url = _detail_url(self.store, variant.pk)
        response = self.api.patch(url, {"name": "Hacked"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_patch_variant_of_other_store_draft_product_returns_404(self):
        variant = self.other(Status.DRAFT).variants.get()
        url = _detail_url(self.store, variant.pk)
        response = self.api.patch(url, {"name": "Hacked"}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_patch_unknown_variant_returns_404(self):
        url = _detail_url(self.store, MISSING_ID)
        response = self.api.patch(url, {"name": "Blue"}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_put_options_sets_them(self):
        url = _options_url(self.store, self.extra.pk)
        body = {"options": {str(self.color.pk): self.red.pk}}
        response = self.api.put(url, body, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.product.pk)
        self.assertEqual(self.extra.option_values.count(), 1)

    def test_put_empty_options_clears_them(self):
        url = _options_url(self.store, self.extra.pk)
        body = {"options": {str(self.color.pk): self.red.pk}}
        self.api.put(url, body, format="json")
        response = self.api.put(url, {"options": {}}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.extra.option_values.count(), 0)

    def test_put_without_options_key_returns_400(self):
        url = _options_url(self.store, self.extra.pk)
        response = self.api.put(url, {}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_put_options_on_own_approved_product_returns_403(self):
        variant = self.mine(Status.APPROVED).variants.get()
        url = _options_url(self.store, variant.pk)
        body = {"options": {str(self.color.pk): self.red.pk}}
        response = self.api.put(url, body, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_put_options_of_other_store_draft_variant_returns_404(self):
        variant = self.other(Status.DRAFT).variants.get()
        url = _options_url(self.store, variant.pk)
        response = self.api.put(url, {"options": {}}, format="json")
        self.assertEqual(response.status_code, 404)


class SellerVariantDefaultTests(SellerVariantTestBase):
    def test_set_default_changes_default_and_returns_detail(self):
        url = _default_url(self.store, self.extra.pk)
        response = self.api.post(url, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.product.pk)
        defaults = [item for item in response.data["variants"] if item["is_default"]]
        self.assertEqual(len(defaults), 1)
        self.assertEqual(defaults[0]["id"], self.extra.pk)
        self.default.refresh_from_db()
        self.assertFalse(self.default.is_default)

    def test_set_default_on_inactive_variant_returns_400(self):
        self.extra.is_active = False
        self.extra.save()
        url = _default_url(self.store, self.extra.pk)
        response = self.api.post(url, format="json")
        self.assertEqual(response.status_code, 400)

    def test_set_default_on_other_store_approved_product_returns_403(self):
        product = self.other(Status.APPROVED)
        extra = make_variant(product, name="Two")
        url = _default_url(self.store, extra.pk)
        response = self.api.post(url, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")

    def test_set_default_on_other_store_draft_product_returns_404(self):
        product = self.other(Status.DRAFT)
        extra = make_variant(product, name="Two")
        url = _default_url(self.store, extra.pk)
        response = self.api.post(url, format="json")
        self.assertEqual(response.status_code, 404)

    def test_set_default_on_own_approved_product_returns_403(self):
        product = self.mine(Status.APPROVED)
        extra = make_variant(product, name="Two")
        url = _default_url(self.store, extra.pk)
        response = self.api.post(url, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.code(response), "product_not_editable")