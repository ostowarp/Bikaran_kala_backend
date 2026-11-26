from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from apps.access.factories import add_member
from apps.catalog.factories import client_for, items
from apps.catalog.models import StoreProduct
from apps.pricing.factories import make_tax_class

from .base import MISSING_ID, StoreProductTestBase


class TaxWarrantyApiBase(StoreProductTestBase):
    def setUp(self):
        super().setUp()
        self.client = client_for(self.owner)

    def list_url(self, store=None):
        return reverse("store-product-list", args=[(store or self.store).pk])

    def detail_url(self, item, store=None):
        return reverse(
            "store-product-detail", args=[(store or self.store).pk, item.pk]
        )

    def post(self, **payload):
        payload.setdefault("variant_id", self.red.pk)
        return self.client.post(self.list_url(), payload, format="json")

    def patch(self, item, **payload):
        return self.client.patch(self.detail_url(item), payload, format="json")

    def tax(self, name="Ten percent", store=None, **values):
        return make_tax_class(store=store or self.store, name=name, **values)


class AddTaxWarrantyApiTests(TaxWarrantyApiBase):
    def test_add_with_tax_class_and_warranty_is_201(self):
        tax_class = self.tax()
        response = self.post(
            tax_class_id=tax_class.pk,
            warranty_days=10,
            warranty_provider="Maker Co",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(
            response.data["tax_class"], {"id": tax_class.pk, "name": "Ten percent"}
        )
        self.assertEqual(response.data["warranty_days"], 10)
        self.assertEqual(response.data["warranty_provider"], "Maker Co")

    def test_add_without_new_fields_uses_defaults(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["tax_class"])
        self.assertEqual(response.data["warranty_days"], 0)
        self.assertEqual(response.data["warranty_provider"], "")

    def test_add_with_null_tax_class_is_201(self):
        response = self.post(tax_class_id=None)
        self.assertEqual(response.status_code, 201)
        self.assertIsNone(response.data["tax_class"])

    def test_add_with_foreign_tax_class_is_404(self):
        foreign = self.tax(name="Other", store=self.other_store)
        response = self.post(tax_class_id=foreign.pk)
        self.assertEqual(response.status_code, 404)
        self.assertFalse(StoreProduct.objects.filter(variant=self.red).exists())

    def test_add_with_missing_tax_class_is_404(self):
        response = self.post(tax_class_id=MISSING_ID)
        self.assertEqual(response.status_code, 404)

    def test_add_with_inactive_tax_class_is_400(self):
        old = self.tax(name="Old", is_active=False)
        response = self.post(tax_class_id=old.pk)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(StoreProduct.objects.filter(variant=self.red).exists())

    def test_add_with_invalid_tax_class_id_is_400(self):
        response = self.post(tax_class_id=0)
        self.assertEqual(response.status_code, 400)

    def test_add_with_warranty_days_out_of_range_is_400(self):
        for value in (-1, 3651):
            with self.subTest(value=value):
                response = self.post(warranty_days=value)
                self.assertEqual(response.status_code, 400)

    def test_add_with_non_numeric_warranty_days_is_400(self):
        response = self.post(warranty_days="abc")
        self.assertEqual(response.status_code, 400)

    def test_add_provider_without_warranty_is_400(self):
        response = self.post(warranty_provider="Maker Co")
        self.assertEqual(response.status_code, 400)
        self.assertFalse(StoreProduct.objects.filter(variant=self.red).exists())

    def test_add_with_too_long_provider_is_400(self):
        response = self.post(warranty_days=7, warranty_provider="x" * 101)
        self.assertEqual(response.status_code, 400)

    def test_add_with_null_provider_is_201(self):
        response = self.post(warranty_days=7, warranty_provider=None)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["warranty_provider"], "")


class UpdateTaxWarrantyApiTests(TaxWarrantyApiBase):
    def test_patch_sets_tax_class(self):
        item = self.offer(self.red)
        tax_class = self.tax()
        response = self.patch(item, tax_class_id=tax_class.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["tax_class"]["id"], tax_class.pk)
        item.refresh_from_db()
        self.assertEqual(item.tax_class_id, tax_class.pk)

    def test_patch_null_clears_tax_class(self):
        item = self.offer(self.red, tax_class=self.tax())
        response = self.patch(item, tax_class_id=None)
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["tax_class"])
        item.refresh_from_db()
        self.assertIsNone(item.tax_class_id)

    def test_patch_with_foreign_tax_class_is_404(self):
        item = self.offer(self.red)
        foreign = self.tax(name="Other", store=self.other_store)
        response = self.patch(item, tax_class_id=foreign.pk)
        self.assertEqual(response.status_code, 404)
        item.refresh_from_db()
        self.assertIsNone(item.tax_class_id)

    def test_patch_with_inactive_tax_class_is_400(self):
        item = self.offer(self.red)
        old = self.tax(name="Old", is_active=False)
        response = self.patch(item, tax_class_id=old.pk)
        self.assertEqual(response.status_code, 400)

    def test_patch_changes_warranty(self):
        item = self.offer(self.red)
        response = self.patch(item, warranty_days=20, warranty_provider="Maker Co")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["warranty_days"], 20)
        self.assertEqual(response.data["warranty_provider"], "Maker Co")

    def test_patch_zero_days_with_existing_provider_is_400(self):
        item = self.offer(self.red, warranty_days=7, warranty_provider="Maker Co")
        response = self.patch(item, warranty_days=0)
        self.assertEqual(response.status_code, 400)
        item.refresh_from_db()
        self.assertEqual(item.warranty_days, 7)

    def test_patch_zero_days_and_empty_provider_clears_warranty(self):
        item = self.offer(self.red, warranty_days=7, warranty_provider="Maker Co")
        response = self.patch(item, warranty_days=0, warranty_provider="")
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.warranty_days, 0)
        self.assertEqual(item.warranty_provider, "")

    def test_patch_without_new_keys_keeps_values(self):
        tax_class = self.tax()
        item = self.offer(
            self.red,
            tax_class=tax_class,
            warranty_days=7,
            warranty_provider="Maker Co",
        )
        response = self.patch(item, is_active=False)
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertFalse(item.is_active)
        self.assertEqual(item.tax_class_id, tax_class.pk)
        self.assertEqual(item.warranty_days, 7)
        self.assertEqual(item.warranty_provider, "Maker Co")

    def test_patch_with_warranty_days_out_of_range_is_400(self):
        item = self.offer(self.red)
        for value in (-1, 3651):
            with self.subTest(value=value):
                response = self.patch(item, warranty_days=value)
                self.assertEqual(response.status_code, 400)

    def test_failed_patch_changes_nothing(self):
        item = self.offer(self.red, warranty_days=7, warranty_provider="Maker Co")
        response = self.patch(item, sku="NEW-1", warranty_days=0)
        self.assertEqual(response.status_code, 400)
        item.refresh_from_db()
        self.assertEqual(item.sku, "")
        self.assertEqual(item.warranty_days, 7)

    def test_patch_requires_update_permission(self):
        item = self.offer(self.red)
        user, _ = add_member(self.store, ["products.product.create"])
        response = client_for(user).patch(
            self.detail_url(item), {"warranty_days": 5}, format="json"
        )
        self.assertEqual(response.status_code, 403)


class OutputTaxWarrantyApiTests(TaxWarrantyApiBase):
    def test_list_shows_tax_class_and_warranty(self):
        tax_class = self.tax()
        self.offer(
            self.red,
            tax_class=tax_class,
            warranty_days=7,
            warranty_provider="Maker Co",
        )
        row = items(self.client.get(self.list_url()))[0]
        self.assertEqual(row["tax_class"], {"id": tax_class.pk, "name": "Ten percent"})
        self.assertEqual(row["warranty_days"], 7)
        self.assertEqual(row["warranty_provider"], "Maker Co")

    def test_detail_shows_null_tax_class(self):
        item = self.offer(self.red)
        response = self.client.get(self.detail_url(item))
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["tax_class"])
        self.assertEqual(response.data["warranty_days"], 0)

    def test_same_variant_has_independent_values_in_two_stores(self):
        self.offer(self.red, warranty_days=7)
        self.offer(self.red, store=self.other_store, warranty_days=20)
        mine = items(self.client.get(self.list_url()))
        theirs = items(
            client_for(self.other_owner).get(self.list_url(self.other_store))
        )
        self.assertEqual([row["warranty_days"] for row in mine], [7])
        self.assertEqual([row["warranty_days"] for row in theirs], [20])

    def test_tax_class_adds_no_queries_per_row(self):
        self.offer(self.red, tax_class=self.tax(name="A"))

        def count():
            with CaptureQueriesContext(connection) as context:
                response = self.client.get(self.list_url())
            self.assertEqual(response.status_code, 200)
            return len(context)

        one_row = count()
        self.offer(self.blue, tax_class=self.tax(name="B"))
        self.assertEqual(count(), one_row)