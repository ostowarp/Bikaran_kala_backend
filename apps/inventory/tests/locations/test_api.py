from django.test import TestCase

from apps.access.factories import add_member, make_store, make_user
from apps.inventory.models import WarehouseLocation
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

from .base import make_location

VIEW = "inventory.warehouse.view"
MANAGE = "inventory.warehouse.manage"
FIELDS = {"id", "code", "name", "is_active", "created_at", "updated_at"}


def list_url(pk, wid):
    return f"/api/v1/stores/{pk}/warehouses/{wid}/locations/"


def detail_url(pk, wid, lid):
    return f"{list_url(pk, wid)}{lid}/"


def codes(response):
    return {row["code"] for row in response.data["results"]}


class LocationApiBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.client = client_for(self.owner)
        self.wh = make_warehouse(self.store, "Main")

    def url(self):
        return list_url(self.store.pk, self.wh.pk)

    def post(self, data, client=None):
        return (client or self.client).post(self.url(), data, format="json")


class LocationPermissionTests(LocationApiBase):
    def test_anonymous_is_rejected(self):
        response = client_for().get(self.url())
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        response = client_for(make_user()).get(self.url())
        self.assertEqual(response.status_code, 404)

    def test_other_store_owner_gets_404(self):
        other_owner, _ = make_store()
        response = client_for(other_owner).get(self.url())
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        user, _ = add_member(self.store, [])
        response = client_for(user).get(self.url())
        self.assertEqual(response.status_code, 403)

    def test_member_with_view_can_list_and_read(self):
        loc = make_location(self.wh, "A-1")
        user, _ = add_member(self.store, [VIEW])
        client = client_for(user)
        self.assertEqual(client.get(self.url()).status_code, 200)
        url = detail_url(self.store.pk, self.wh.pk, loc.pk)
        self.assertEqual(client.get(url).status_code, 200)

    def test_member_with_view_only_cannot_create(self):
        user, _ = add_member(self.store, [VIEW])
        response = self.post({"code": "A-1"}, client_for(user))
        self.assertEqual(response.status_code, 403)

    def test_member_with_manage_can_create(self):
        user, _ = add_member(self.store, [MANAGE])
        response = self.post({"code": "A-1"}, client_for(user))
        self.assertEqual(response.status_code, 201)

    def test_unknown_or_central_warehouse_gets_404(self):
        central = make_warehouse(None, "Central")
        url = list_url(self.store.pk, central.pk)
        self.assertEqual(self.client.get(url).status_code, 404)
        url = list_url(self.store.pk, 999999)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_other_store_warehouse_gets_404(self):
        _, other_store = make_store()
        other = make_warehouse(other_store, "Other")
        url = list_url(self.store.pk, other.pk)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_warehouse_404_comes_before_body_400(self):
        url = list_url(self.store.pk, 999999)
        response = self.client.post(url, {"foo": 1}, format="json")
        self.assertEqual(response.status_code, 404)


class LocationListTests(LocationApiBase):
    def test_lists_only_this_warehouse(self):
        make_location(self.wh, "A-1")
        other = make_warehouse(self.store, "Second")
        make_location(other, "B-1")
        response = self.client.get(self.url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(codes(response), {"A-1"})

    def test_prefix_filter(self):
        for code in ("A-03", "A-3-2", "A-30", "B-1"):
            make_location(self.wh, code)
        response = self.client.get(self.url() + "?prefix=a-03")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(codes(response), {"A-03", "A-3-2"})

    def test_bad_prefix_gets_400(self):
        for value in ("a b", ""):
            response = self.client.get(self.url(), {"prefix": value})
            self.assertEqual(response.status_code, 400)
            self.assertIn("prefix", details(response))

    def test_is_active_filter(self):
        make_location(self.wh, "A-1")
        make_location(self.wh, "A-2", is_active=False)
        on = self.client.get(self.url(), {"is_active": "true"})
        off = self.client.get(self.url(), {"is_active": "false"})
        both = self.client.get(self.url())
        self.assertEqual(codes(on), {"A-1"})
        self.assertEqual(codes(off), {"A-2"})
        self.assertEqual(codes(both), {"A-1", "A-2"})

    def test_bad_is_active_gets_400(self):
        response = self.client.get(self.url(), {"is_active": "maybe"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_active", details(response))

    def test_pagination(self):
        for code in ("A-1", "A-2", "A-3"):
            make_location(self.wh, code)
        response = self.client.get(self.url(), {"page_size": 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)

    def test_row_fields(self):
        make_location(self.wh, "A-1")
        response = self.client.get(self.url())
        self.assertEqual(set(response.data["results"][0]), FIELDS)


class LocationCreateTests(LocationApiBase):
    def test_creates_with_clean_code(self):
        response = self.post({"code": "a-03-2-b", "name": "  Shelf  "})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["code"], "A-03-2-B")
        self.assertEqual(response.data["name"], "Shelf")
        self.assertTrue(response.data["is_active"])
        rows = WarehouseLocation.objects.filter(warehouse=self.wh)
        self.assertEqual(rows.count(), 1)

    def test_name_is_optional(self):
        response = self.post({"code": "A-1"})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "")

    def test_duplicate_key_gets_400(self):
        make_location(self.wh, "A-3-2-B")
        response = self.post({"code": "a-03-2-b"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("code", details(response))

    def test_same_code_in_another_warehouse_is_fine(self):
        other = make_warehouse(self.store, "Second")
        make_location(other, "A-1")
        self.assertEqual(self.post({"code": "A-1"}).status_code, 201)

    def test_missing_code_gets_400(self):
        response = self.post({"name": "x"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("code", details(response))

    def test_invalid_code_gets_400(self):
        for value in ("A B", "-A", "A-", ""):
            response = self.post({"code": value})
            self.assertEqual(response.status_code, 400, value)
            self.assertIn("code", details(response))

    def test_too_long_name_gets_400(self):
        response = self.post({"code": "A-1", "name": "x" * 101})
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", details(response))

    def test_unknown_field_gets_400(self):
        response = self.post({"code": "A-1", "foo": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("foo", details(response))

    def test_multipart_gets_415(self):
        response = self.client.post(
            self.url(), {"code": "A-1"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)

    def test_inactive_warehouse_gets_400(self):
        self.wh.is_active = False
        self.wh.save()
        response = self.post({"code": "A-1"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse", details(response))


class LocationDetailTests(LocationApiBase):
    def url_for(self, loc, wh=None):
        return detail_url(self.store.pk, (wh or self.wh).pk, loc.pk)

    def test_shows_one_location(self):
        loc = make_location(self.wh, "A-1", name="Shelf")
        response = self.client.get(self.url_for(loc))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["id"], loc.pk)

    def test_unknown_location_gets_404(self):
        url = detail_url(self.store.pk, self.wh.pk, 999999)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_location_of_another_warehouse_gets_404(self):
        other = make_warehouse(self.store, "Second")
        loc = make_location(other, "A-1")
        response = self.client.get(self.url_for(loc))
        self.assertEqual(response.status_code, 404)

    def test_delete_is_not_allowed(self):
        loc = make_location(self.wh, "A-1")
        response = self.client.delete(self.url_for(loc))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(WarehouseLocation.objects.filter(pk=loc.pk).exists())