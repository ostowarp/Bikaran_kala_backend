from apps.access.factories import add_member, make_user
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for

from .base import make_location
from .test_api import (
    MANAGE,
    VIEW,
    LocationApiBase,
    detail_url,
)


def action_url(pk, wid, lid, name):
    return f"{detail_url(pk, wid, lid)}{name}/"


class LocationRenameTests(LocationApiBase):
    def url_for(self, loc, wh=None):
        return detail_url(self.store.pk, (wh or self.wh).pk, loc.pk)

    def patch(self, data, loc, client=None):
        return (client or self.client).patch(
            self.url_for(loc), data, format="json"
        )

    def test_renames_location(self):
        loc = make_location(self.wh, "A-1", name="Old")
        response = self.patch({"name": "New"}, loc)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "New")

    def test_code_is_immutable(self):
        loc = make_location(self.wh, "A-1")
        response = self.patch({"code": "B-1", "name": "X"}, loc)
        self.assertEqual(response.status_code, 400)
        self.assertIn("code", details(response))

    def test_is_active_field_gets_400(self):
        loc = make_location(self.wh, "A-1")
        response = self.patch({"is_active": False, "name": "X"}, loc)
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_active", details(response))

    def test_unknown_field_gets_400(self):
        loc = make_location(self.wh, "A-1")
        response = self.patch({"foo": 1, "name": "X"}, loc)
        self.assertEqual(response.status_code, 400)
        self.assertIn("foo", details(response))

    def test_missing_name_gets_400(self):
        loc = make_location(self.wh, "A-1")
        response = self.patch({}, loc)
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", details(response))

    def test_too_long_name_gets_400(self):
        loc = make_location(self.wh, "A-1")
        response = self.patch({"name": "x" * 101}, loc)
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", details(response))

    def test_view_only_member_cannot_patch(self):
        loc = make_location(self.wh, "A-1")
        user, _ = add_member(self.store, [VIEW])
        response = self.patch({"name": "X"}, loc, client_for(user))
        self.assertEqual(response.status_code, 403)

    def test_manage_member_can_patch(self):
        loc = make_location(self.wh, "A-1")
        user, _ = add_member(self.store, [MANAGE])
        response = self.patch({"name": "X"}, loc, client_for(user))
        self.assertEqual(response.status_code, 200)

    def test_non_member_gets_404(self):
        loc = make_location(self.wh, "A-1")
        response = self.patch(
            {"name": "X"}, loc, client_for(make_user())
        )
        self.assertEqual(response.status_code, 404)

    def test_anonymous_is_rejected(self):
        loc = make_location(self.wh, "A-1")
        response = self.patch({"name": "X"}, loc, client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_put_is_not_allowed(self):
        loc = make_location(self.wh, "A-1")
        response = self.client.put(
            self.url_for(loc), {"name": "X"}, format="json"
        )
        self.assertEqual(response.status_code, 405)


class LocationToggleTests(LocationApiBase):
    def toggle_url(self, loc, name):
        return action_url(self.store.pk, self.wh.pk, loc.pk, name)

    def toggle(self, loc, name, client=None):
        url = self.toggle_url(loc, name)
        return (client or self.client).post(url, format="json")

    def test_activates_inactive_location(self):
        loc = make_location(self.wh, "A-1", is_active=False)
        response = self.toggle(loc, "activate")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_active"])

    def test_activate_is_idempotent(self):
        loc = make_location(self.wh, "A-1")
        response = self.toggle(loc, "activate")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_active"])

    def test_activate_in_inactive_warehouse_gets_400(self):
        loc = make_location(self.wh, "A-1", is_active=False)
        self.wh.is_active = False
        self.wh.save()
        response = self.toggle(loc, "activate")
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse", details(response))

    def test_deactivates_active_location(self):
        loc = make_location(self.wh, "A-1")
        response = self.toggle(loc, "deactivate")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])

    def test_deactivate_is_idempotent(self):
        loc = make_location(self.wh, "A-1", is_active=False)
        response = self.toggle(loc, "deactivate")
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])

    def test_deactivate_in_inactive_warehouse_is_ok(self):
        loc = make_location(self.wh, "A-1")
        self.wh.is_active = False
        self.wh.save()
        response = self.toggle(loc, "deactivate")
        self.assertEqual(response.status_code, 200)

    def test_view_only_member_cannot_toggle(self):
        loc = make_location(self.wh, "A-1")
        user, _ = add_member(self.store, [VIEW])
        response = self.toggle(loc, "activate", client_for(user))
        self.assertEqual(response.status_code, 403)

    def test_manage_member_can_toggle(self):
        loc = make_location(self.wh, "A-1", is_active=False)
        user, _ = add_member(self.store, [MANAGE])
        response = self.toggle(loc, "activate", client_for(user))
        self.assertEqual(response.status_code, 200)

    def test_non_member_gets_404(self):
        loc = make_location(self.wh, "A-1")
        user = make_user()
        response = self.toggle(loc, "activate", client_for(user))
        self.assertEqual(response.status_code, 404)

    def test_unknown_location_gets_404(self):
        url = action_url(self.store.pk, self.wh.pk, 999999, "activate")
        response = self.client.post(url, format="json")
        self.assertEqual(response.status_code, 404)

    def test_delete_on_action_is_405(self):
        loc = make_location(self.wh, "A-1")
        url = self.toggle_url(loc, "activate")
        response = self.client.delete(url)
        self.assertEqual(response.status_code, 405)