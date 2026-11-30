from django.test import TestCase
from django.urls import reverse

from apps.access.factories import make_store
from apps.catalog.factories import client_for, make_product, make_staff
from apps.catalog.models import CatalogProduct

ADMIN_LIST = "/api/v1/admin/catalog/products/"
CREATE = "platform.catalog.product.create"
UPDATE = "platform.catalog.product.update"
TOO_LONG = "a" * 256


class AdminEnglishNameApiTests(TestCase):
    def setUp(self):
        self.api = client_for(make_staff([CREATE, UPDATE]))

    def test_create_with_english_name(self):
        response = self.api.post(
            ADMIN_LIST,
            {"name": "Alpha", "english_name": "iPhone 15 Pro"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["english_name"], "iPhone 15 Pro")
        product = CatalogProduct.objects.get(pk=response.data["id"])
        self.assertEqual(product.english_name, "iPhone 15 Pro")

    def test_create_without_english_name_is_empty(self):
        response = self.api.post(ADMIN_LIST, {"name": "Alpha"}, format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["english_name"], "")

    def test_create_rejects_too_long_english_name(self):
        response = self.api.post(
            ADMIN_LIST,
            {"name": "Alpha", "english_name": TOO_LONG},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(CatalogProduct.objects.count(), 0)

    def test_patch_sets_and_clears_english_name(self):
        product = make_product(name="Alpha")
        url = f"{ADMIN_LIST}{product.pk}/"
        response = self.api.patch(
            url, {"english_name": "Galaxy S24"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["english_name"], "Galaxy S24")
        product.refresh_from_db()
        self.assertEqual(product.english_name, "Galaxy S24")
        response = self.api.patch(url, {"english_name": ""}, format="json")
        self.assertEqual(response.status_code, 200)
        product.refresh_from_db()
        self.assertEqual(product.english_name, "")

    def test_patch_rejects_too_long_english_name(self):
        product = make_product(name="Alpha")
        response = self.api.patch(
            f"{ADMIN_LIST}{product.pk}/",
            {"english_name": TOO_LONG},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        product.refresh_from_db()
        self.assertEqual(product.english_name, "")


class SellerEnglishNameApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.api = client_for(self.owner)
        self.list_url = reverse(
            "store-catalog-product-list", args=[self.store.pk]
        )

    def _own_draft(self):
        return make_product(
            name="Mine",
            store=self.store,
            created_by=self.owner,
            status=CatalogProduct.Status.DRAFT,
        )

    def _detail_url(self, product):
        return reverse(
            "store-catalog-product-detail", args=[self.store.pk, product.pk]
        )

    def test_create_with_english_name(self):
        response = self.api.post(
            self.list_url,
            {"name": "Alpha", "english_name": "iPhone 15 Pro"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["english_name"], "iPhone 15 Pro")
        product = CatalogProduct.objects.get(pk=response.data["id"])
        self.assertEqual(product.english_name, "iPhone 15 Pro")

    def test_create_without_english_name_is_empty(self):
        response = self.api.post(
            self.list_url, {"name": "Alpha"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["english_name"], "")

    def test_patch_own_draft_sets_english_name(self):
        product = self._own_draft()
        response = self.api.patch(
            self._detail_url(product),
            {"english_name": "Galaxy S24"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["english_name"], "Galaxy S24")
        product.refresh_from_db()
        self.assertEqual(product.english_name, "Galaxy S24")

    def test_patch_rejects_too_long_english_name(self):
        product = self._own_draft()
        response = self.api.patch(
            self._detail_url(product),
            {"english_name": TOO_LONG},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        product.refresh_from_db()
        self.assertEqual(product.english_name, "")