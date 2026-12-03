from django.test import TestCase

from apps.access.factories import add_member, make_store, make_user
from apps.inventory.warehouses.rules import max_warehouses_for

from .api_base import client_for, payload
from .base import fill_warehouses, make_warehouse

VIEW = "inventory.warehouse.view"
MANAGE = "inventory.warehouse.manage"
FIELDS = {
    "id",
    "name",
    "province",
    "city",
    "address",
    "postal_code",
    "is_active",
    "is_default",
    "created_at",
    "updated_at",
}


def list_url(pk):
    return f"/api/v1/stores/{pk}/warehouses/"


def detail_url(pk, wid):
    return f"/api/v1/stores/{pk}/warehouses/{wid}/"


def action_url(pk, wid, name):
    return f"{detail_url(pk, wid)}{name}/"


class SellerWarehouseApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.client = client_for(self.owner)

    def test_owner_lists_only_own_warehouses(self):
        mine = make_warehouse(self.store, "Mine")
        make_warehouse(None, "Central")
        response = self.client.get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual([w["id"] for w in response.data], [mine.pk])

    def test_owner_creates_first_as_default(self):
        response = self.client.post(list_url(self.store.pk), payload(), format="json")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), FIELDS)
        self.assertTrue(response.data["is_default"])

    def test_owner_creates_second_not_default(self):
        make_warehouse(self.store, "A")
        response = self.client.post(
            list_url(self.store.pk), payload(name="B"), format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.data["is_default"])

    def test_unknown_field_returns_400(self):
        response = self.client.post(
            list_url(self.store.pk), payload(foo="x"), format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("foo", response.data["error"]["details"])

    def test_empty_address_returns_400(self):
        response = self.client.post(
            list_url(self.store.pk), payload(address=""), format="json"
        )
        self.assertEqual(response.status_code, 400)

    def test_duplicate_name_returns_400(self):
        make_warehouse(self.store, "Main")
        response = self.client.post(list_url(self.store.pk), payload(), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", response.data["error"]["details"])

    def test_limit_returns_400(self):
        fill_warehouses(self.store, max_warehouses_for(self.store))
        response = self.client.post(list_url(self.store.pk), payload(), format="json")
        self.assertEqual(response.status_code, 400)
        self.assertIn("non_field_errors", response.data["error"]["details"])

    def test_owner_updates_name(self):
        w = make_warehouse(self.store, "Old")
        response = self.client.patch(
            detail_url(self.store.pk, w.pk), {"name": "New"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        w.refresh_from_db()
        self.assertEqual(w.name, "New")

    def test_owner_sets_default(self):
        make_warehouse(self.store, "A", is_default=True)
        b = make_warehouse(self.store, "B")
        response = self.client.post(action_url(self.store.pk, b.pk, "set-default"))
        self.assertEqual(response.status_code, 200)
        b.refresh_from_db()
        self.assertTrue(b.is_default)

    def test_owner_cannot_deactivate_default(self):
        w = make_warehouse(self.store, "Main", is_default=True)
        response = self.client.post(action_url(self.store.pk, w.pk, "deactivate"))
        self.assertEqual(response.status_code, 400)
        w.refresh_from_db()
        self.assertTrue(w.is_active)

    def test_owner_activates_inactive(self):
        w = make_warehouse(self.store, "B", is_active=False)
        response = self.client.post(action_url(self.store.pk, w.pk, "activate"))
        self.assertEqual(response.status_code, 200)
        w.refresh_from_db()
        self.assertTrue(w.is_active)

    def test_non_member_gets_404(self):
        response = client_for(make_user()).get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        user, _ = add_member(self.store, [])
        response = client_for(user).get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 403)

    def test_member_with_view_can_list(self):
        user, _ = add_member(self.store, [VIEW])
        response = client_for(user).get(list_url(self.store.pk))
        self.assertEqual(response.status_code, 200)

    def test_member_with_view_only_cannot_create(self):
        user, _ = add_member(self.store, [VIEW])
        response = client_for(user).post(
            list_url(self.store.pk), payload(), format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_member_with_view_only_cannot_patch(self):
        w = make_warehouse(self.store, "Main")
        user, _ = add_member(self.store, [VIEW])
        response = client_for(user).patch(
            detail_url(self.store.pk, w.pk), {"name": "X"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_member_with_view_and_manage_can_create(self):
        user, _ = add_member(self.store, [VIEW, MANAGE])
        response = client_for(user).post(
            list_url(self.store.pk), payload(), format="json"
        )
        self.assertEqual(response.status_code, 201)

    def test_anonymous_gets_401_or_403(self):
        response = client_for().get(list_url(self.store.pk))
        self.assertIn(response.status_code, (401, 403))

    def test_delete_is_not_allowed(self):
        w = make_warehouse(self.store, "Main")
        response = self.client.delete(detail_url(self.store.pk, w.pk))
        self.assertEqual(response.status_code, 405)

    def test_put_is_not_allowed(self):
        w = make_warehouse(self.store, "Main")
        response = self.client.put(
            detail_url(self.store.pk, w.pk), payload(), format="json"
        )
        self.assertEqual(response.status_code, 405)

    def test_multipart_is_rejected(self):
        response = self.client.post(
            list_url(self.store.pk), payload(), format="multipart"
        )
        self.assertEqual(response.status_code, 415)

    def test_warehouse_of_other_store_returns_404(self):
        _, other_store = make_store()
        other_w = make_warehouse(other_store, "Theirs")
        response = self.client.get(detail_url(self.store.pk, other_w.pk))
        self.assertEqual(response.status_code, 404)