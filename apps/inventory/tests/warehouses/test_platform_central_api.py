from django.test import TestCase

from apps.access.factories import add_platform_member, make_store
from apps.inventory.warehouses.rules import max_warehouses_for

from .api_base import client_for, payload
from .base import fill_warehouses, make_warehouse

VIEW = "platform.inventory.stock.view"
ADJUST = "platform.inventory.stock.adjust"
LIST_URL = "/api/v1/admin/warehouses/"


def detail_url(wid):
    return f"{LIST_URL}{wid}/"


class AdminCentralWarehouseApiTests(TestCase):
    def setUp(self):
        self.staff, _ = add_platform_member([VIEW, ADJUST])
        self.client = client_for(self.staff)

    def test_list_empty(self):
        response = self.client.get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_view_member_can_list(self):
        make_warehouse(None, "A")
        user, _ = add_platform_member([VIEW])
        response = client_for(user).get(LIST_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 1)

    def test_view_only_cannot_create(self):
        user, _ = add_platform_member([VIEW])
        response = client_for(user).post(
            LIST_URL, payload(name="Central"), format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_adjust_member_creates(self):
        response = self.client.post(
            LIST_URL, payload(name="Central"), format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["is_default"])

    def test_store_warehouses_are_not_in_central_list(self):
        _, store = make_store()
        make_warehouse(store, "Seller")
        response = self.client.get(LIST_URL)
        self.assertEqual(response.data, [])

    def test_seller_warehouse_via_central_detail_returns_404(self):
        _, store = make_store()
        w = make_warehouse(store, "Seller")
        response = self.client.get(detail_url(w.pk))
        self.assertEqual(response.status_code, 404)

    def test_central_limit_enforced(self):
        fill_warehouses(None, max_warehouses_for(None))
        response = self.client.post(
            LIST_URL, payload(name="TooMany"), format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("non_field_errors", response.data["error"]["details"])

    def test_anonymous_gets_401_or_403(self):
        response = client_for().get(LIST_URL)
        self.assertIn(response.status_code, (401, 403))

    def test_delete_returns_405(self):
        w = make_warehouse(None, "X")
        response = self.client.delete(detail_url(w.pk))
        self.assertEqual(response.status_code, 405)

    def test_multipart_returns_415(self):
        response = self.client.post(
            LIST_URL, payload(name="Central"), format="multipart"
        )
        self.assertEqual(response.status_code, 415)