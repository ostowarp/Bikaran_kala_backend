from django.test import TestCase
from django.urls import reverse

from apps.access.factories import add_member, make_store
from apps.catalog.factories import client_for

VIEW = "products.product.view"
CREATE = "products.product.create"
UPDATE = "products.product.update"


def _rows(data):
    """فهرست ردیف‌ها، چه پاسخ صفحه‌بندی‌شده باشد چه ساده."""
    if isinstance(data, dict):
        return data["results"]
    return data


class SellerCanEditPermissionTests(TestCase):
    """can_edit فقط وقتی true است که کاربر مجوز update هم داشته باشد."""

    def setUp(self):
        self.owner, self.store = make_store()
        self.owner_client = client_for(self.owner)
        response = self.owner_client.post(
            self._list_url(), {"name": "Draft product"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.product_id = response.json()["id"]

    def _list_url(self):
        return reverse("store-catalog-product-list", args=[self.store.pk])

    def _detail_url(self):
        return reverse(
            "store-catalog-product-detail", args=[self.store.pk, self.product_id]
        )

    def _member_client(self, codes):
        user, _ = add_member(self.store, codes)
        return client_for(user)

    def _row_in_list(self, client):
        response = client.get(self._list_url())
        self.assertEqual(response.status_code, 200)
        rows = _rows(response.json())
        return next(row for row in rows if row["id"] == self.product_id)

    def test_owner_detail_can_edit_true(self):
        response = self.owner_client.get(self._detail_url())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["is_mine"])
        self.assertTrue(response.json()["can_edit"])

    def test_view_only_member_detail_can_edit_false(self):
        client = self._member_client([VIEW])
        response = client.get(self._detail_url())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["is_mine"])
        self.assertFalse(response.json()["can_edit"])

    def test_view_only_member_list_can_edit_false(self):
        row = self._row_in_list(self._member_client([VIEW]))
        self.assertTrue(row["is_mine"])
        self.assertFalse(row["can_edit"])

    def test_update_member_detail_can_edit_true(self):
        client = self._member_client([VIEW, UPDATE])
        response = client.get(self._detail_url())
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["can_edit"])

    def test_update_member_list_can_edit_true(self):
        row = self._row_in_list(self._member_client([VIEW, UPDATE]))
        self.assertTrue(row["is_mine"])
        self.assertTrue(row["can_edit"])

    def test_owner_create_response_can_edit_true(self):
        response = self.owner_client.post(
            self._list_url(), {"name": "Second draft"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["can_edit"])

    def test_create_only_member_create_response_can_edit_false(self):
        client = self._member_client([VIEW, CREATE])
        response = client.post(
            self._list_url(), {"name": "Member draft"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.json()["is_mine"])
        self.assertFalse(response.json()["can_edit"])

    def test_update_member_patch_response_can_edit_true(self):
        client = self._member_client([VIEW, UPDATE])
        response = client.patch(
            self._detail_url(), {"name": "Renamed"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["name"], "Renamed")
        self.assertTrue(response.json()["can_edit"])