from django.test import TestCase

from apps.access.factories import add_platform_member, make_store

from .api_base import client_for, payload
from .base import make_warehouse

VIEW = "platform.inventory.stock.view"
ADJUST = "platform.inventory.stock.adjust"


def list_url(store_id):
    return f"/api/v1/admin/stores/{store_id}/warehouses/"


def detail_url(store_id, wid):
    return f"{list_url(store_id)}{wid}/"


class AdminStoreWarehouseApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.w = make_warehouse(self.store, "Main")
        self.staff, _ = add_platform_member([VIEW, ADJUST])
        self.client = client_for(self.staff)

    def test_list_shows_store_warehouses(self):
        response = self.client.get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([w["id"] for w in response.data], [self.w.pk])

    def test_view_only_can_get_detail(self):
        user, _ = add_platform_member([VIEW])
        response = client_for(user).get(detail_url(self.store.pk, self.w.pk))
        self.assertEqual(response.status_code, 200)

    def test_view_only_cannot_patch(self):
        user, _ = add_platform_member([VIEW])
        response = client_for(user).patch(
            detail_url(self.store.pk, self.w.pk),
            {"name": "Admin-Edit"},
            format="json",
        )
        self.assertEqual(response.status_code, 403)

    def test_adjust_can_patch(self):
        response = self.client.patch(
            detail_url(self.store.pk, self.w.pk),
            {"name": "Admin-Edit"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.w.refresh_from_db()
        self.assertEqual(self.w.name, "Admin-Edit")

    def test_patch_does_not_change_owner(self):
        original_store_id = self.w.store_id
        self.client.patch(
            detail_url(self.store.pk, self.w.pk),
            {"name": "Admin-Edit"},
            format="json",
        )
        self.w.refresh_from_db()
        self.assertEqual(self.w.store_id, original_store_id)

    def test_patch_preserves_default_and_active(self):
        self.w.is_default = True
        self.w.save()
        self.client.patch(
            detail_url(self.store.pk, self.w.pk),
            {"name": "New"},
            format="json",
        )
        self.w.refresh_from_db()
        self.assertTrue(self.w.is_default)
        self.assertTrue(self.w.is_active)

    def test_unknown_store_returns_404(self):
        response = self.client.get(list_url(999999))
        self.assertEqual(response.status_code, 404)

    def test_warehouse_of_other_store_returns_404(self):
        _, other_store = make_store()
        other_w = make_warehouse(other_store, "Theirs")
        response = self.client.get(detail_url(self.store.pk, other_w.pk))
        self.assertEqual(response.status_code, 404)

    def test_central_warehouse_via_this_url_returns_404(self):
        central = make_warehouse(None, "Central")
        response = self.client.get(detail_url(self.store.pk, central.pk))
        self.assertEqual(response.status_code, 404)

    def test_post_list_returns_405(self):
        response = self.client.post(
            list_url(self.store.pk), payload(), format="json"
        )
        self.assertEqual(response.status_code, 405)

    def test_delete_returns_405(self):
        response = self.client.delete(detail_url(self.store.pk, self.w.pk))
        self.assertEqual(response.status_code, 405)

    def test_multipart_patch_returns_415(self):
        response = self.client.patch(
            detail_url(self.store.pk, self.w.pk),
            {"name": "X"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)

    def test_anonymous_gets_401_or_403(self):
        response = client_for().get(list_url(self.store.pk))
        self.assertIn(response.status_code, (401, 403))

    def test_member_without_view_cannot_list(self):
        user, _ = add_platform_member([])
        response = client_for(user).get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 403)