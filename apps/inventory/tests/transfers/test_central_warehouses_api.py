"""Seller API for listing active central warehouses."""

from django.test import TestCase

from apps.access.factories import add_member, make_store
from apps.inventory.models import Warehouse
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import ADDRESS, make_warehouse

CREATE = "inventory.transfer.create"
VIEW = "inventory.transfer.view"
STOCK_VIEW = "inventory.stock.view"
FIELDS = {"id", "name", "province", "city", "address", "postal_code", "is_default"}


def list_url(pk):
    return f"/api/v1/stores/{pk}/central-warehouses/"


class StoreCentralWarehouseListApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.client = client_for(self.owner)
        self.default_wh = make_warehouse(
            None, "Zeta", is_default=True, postal_code="1234567890"
        )
        self.alpha = make_warehouse(None, "Alpha")
        self.beta = make_warehouse(None, "Beta")
        self.inactive = make_warehouse(None, "Closed", is_active=False)
        self.own_wh = make_warehouse(self.store, "Mine")
        _, other_store = make_store()
        self.other_wh = make_warehouse(other_store, "Other")

    def get(self, query="", client=None, store_id=None):
        pk = self.store.pk if store_id is None else store_id
        return (client or self.client).get(f"{list_url(pk)}{query}")

    def ids(self, response):
        return [row["id"] for row in response.data["results"]]

    def test_only_active_central_warehouses_returned(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        got = set(self.ids(response))
        self.assertEqual(got, {self.default_wh.pk, self.alpha.pk, self.beta.pk})

    def test_default_comes_first_then_by_name(self):
        response = self.get()
        self.assertEqual(
            self.ids(response),
            [self.default_wh.pk, self.alpha.pk, self.beta.pk],
        )
        flags = [row["is_default"] for row in response.data["results"]]
        self.assertEqual(flags, [True, False, False])

    def test_empty_list_when_no_active_central(self):
        Warehouse.objects.filter(store__isnull=True).update(
            is_default=False, is_active=False
        )
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response.data["results"], [])

    def test_row_fields_and_values(self):
        row = self.get().data["results"][0]
        self.assertEqual(set(row), FIELDS)
        self.assertEqual(row["id"], self.default_wh.pk)
        self.assertEqual(row["name"], "Zeta")
        self.assertEqual(row["postal_code"], "1234567890")
        self.assertTrue(row["is_default"])
        self.assertEqual(row["province"], ADDRESS["province"])
        self.assertEqual(row["city"], ADDRESS["city"])
        self.assertEqual(row["address"], ADDRESS["address"])

    def test_response_is_paginated(self):
        response = self.get("?page_size=2")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertIsNotNone(response.data["next"])

    def test_member_with_create_permission_gets_200(self):
        user, _ = add_member(self.store, [CREATE])
        response = self.get(client=client_for(user))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)

    def test_member_with_view_only_gets_403(self):
        user, _ = add_member(self.store, [VIEW])
        self.assertEqual(self.get(client=client_for(user)).status_code, 403)

    def test_member_with_stock_view_only_gets_403(self):
        user, _ = add_member(self.store, [STOCK_VIEW])
        self.assertEqual(self.get(client=client_for(user)).status_code, 403)

    def test_stranger_gets_404(self):
        stranger, _ = make_store()
        self.assertEqual(self.get(client=client_for(stranger)).status_code, 404)

    def test_missing_store_gets_404(self):
        self.assertEqual(self.get(store_id=999999).status_code, 404)

    def test_anonymous_is_rejected(self):
        self.assertIn(self.get(client=client_for()).status_code, UNAUTHENTICATED)

    def test_write_methods_are_405(self):
        url = list_url(self.store.pk)
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(url, {}, format="json")
                self.assertEqual(response.status_code, 405)