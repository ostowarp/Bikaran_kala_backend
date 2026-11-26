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
)
from apps.catalog.models import Attribute, CatalogProduct, CategoryAttribute

TYPES = Attribute.ValueType
Status = CatalogProduct.Status


def _url(store, product_id):
    return reverse("store-catalog-product-specs", args=[store.pk, product_id])


class SellerSpecTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.category = make_category()
        self.weight = make_attribute(value_type=TYPES.NUMBER)
        self.os = make_attribute(value_type=TYPES.SELECT)
        for attribute in (self.weight, self.os):
            CategoryAttribute.objects.create(
                category=self.category, attribute=attribute
            )
        self.android = make_option(self.os)
        self.product = self.mine(Status.DRAFT)

    def mine(self, status):
        return make_product(
            store=self.store,
            created_by=self.owner,
            category=self.category,
            status=status,
        )

    def other(self, status, **kwargs):
        other_owner, other_store = make_store()
        return make_product(
            store=other_store,
            created_by=other_owner,
            category=self.category,
            status=status,
            **kwargs,
        )

    def specs(self):
        return {str(self.weight.pk): 5, str(self.os.pk): self.android.pk}

    def put(self, api, product, specs=None):
        body = {"specs": self.specs() if specs is None else specs}
        return api.put(_url(self.store, product.pk), body, format="json")


class SellerSpecAccessTests(SellerSpecTestBase):
    def test_anonymous_is_rejected(self):
        response = self.put(APIClient(), self.product)
        self.assertIn(response.status_code, (401, 403))

    def test_stranger_gets_404(self):
        response = self.put(client_for(make_user()), self.product)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"customers.customer.view"})
        response = self.put(client_for(member), self.product)
        self.assertEqual(response.status_code, 403)

    def test_view_only_member_gets_403(self):
        viewer, _ = add_member(self.store, {"products.product.view"})
        response = self.put(client_for(viewer), self.product)
        self.assertEqual(response.status_code, 403)

    def test_update_member_gets_200(self):
        editor, _ = add_member(self.store, {"products.product.update"})
        response = self.put(client_for(editor), self.product)
        self.assertEqual(response.status_code, 200)


class SellerSpecBehaviorTests(SellerSpecTestBase):
    def setUp(self):
        super().setUp()
        self.api = client_for(self.owner)

    def test_owner_sets_specs_on_draft(self):
        response = self.put(self.api, self.product)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.product.pk)
        self.assertEqual(self.product.spec_values.count(), 2)
        self.assertEqual(
            len(response.data["spec_values"]), self.product.spec_values.count()
        )
        self.assertTrue(response.data["is_mine"])
        self.assertTrue(response.data["can_edit"])
        self.assertNotIn("created_by", response.data)
        self.assertNotIn("created_by_store_id", response.data)

    def test_rejected_product_can_be_updated(self):
        product = self.mine(Status.REJECTED)
        response = self.put(self.api, product)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(product.spec_values.count(), 2)

    def test_own_approved_product_is_not_editable(self):
        product = self.mine(Status.APPROVED)
        response = self.put(self.api, product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["error"]["code"], "product_not_editable")
        self.assertEqual(product.spec_values.count(), 0)

    def test_own_pending_product_is_not_editable(self):
        product = self.mine(Status.PENDING)
        response = self.put(self.api, product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(product.spec_values.count(), 0)

    def test_visible_product_of_other_store_is_not_editable(self):
        product = self.other(Status.APPROVED, is_active=True)
        response = self.put(self.api, product)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(product.spec_values.count(), 0)

    def test_invisible_product_of_other_store_returns_404(self):
        product = self.other(Status.DRAFT)
        response = self.put(self.api, product)
        self.assertEqual(response.status_code, 404)

    def test_unknown_product_returns_404(self):
        response = self.api.put(
            _url(self.store, 999999), {"specs": {}}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_unknown_attribute_id_returns_400(self):
        response = self.put(self.api, self.product, {"999999": 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.product.spec_values.count(), 0) 