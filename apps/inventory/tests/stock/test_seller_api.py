from decimal import Decimal

from apps.access.factories import add_member, make_store
from apps.inventory.models import StockItem
from apps.inventory.tests.warehouses.base import ADDRESS, make_warehouse

from .api_base import UNAUTHENTICATED, SellerStockTestBase, client_for, details
from .base import make_stock_item, make_stock_variant

VIEW = "inventory.stock.view"
ADJUST = "inventory.stock.adjust"
ITEM_FIELDS = {
    "id", "warehouse", "variant", "unit", "quantity", "owner_store_id",
    "updated_at", "placed", "unplaced",
}


def stock_url(pk):
    return f"/api/v1/stores/{pk}/stock/"


def adjust_url(pk):
    return f"{stock_url(pk)}adjust/"


def body(warehouse, variant, change="10", **extra):
    return {
        "warehouse_id": warehouse.pk,
        "variant_id": variant.pk,
        "change": change,
        **extra,
    }


class SellerAdjustApiTests(SellerStockTestBase):
    def post(self, data=None, client=None):
        if data is None:
            data = body(self.wh, self.variant)
        return (client or self.client).post(
            adjust_url(self.store.pk), data, format="json"
        )

    def test_first_adjust_is_opening(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["kind"], "opening")
        self.assertEqual(Decimal(response.data["quantity_after"]), Decimal("10"))
        self.assertEqual(StockItem.objects.get().quantity, Decimal("10"))

    def test_second_adjust_is_adjustment_with_reason(self):
        self.post()
        response = self.post(
            body(self.wh, self.variant, "-4", reason="شمارش دوباره")
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["kind"], "adjustment")
        self.assertEqual(response.data["reason"], "شمارش دوباره")
        self.assertEqual(Decimal(response.data["quantity_after"]), Decimal("6"))

    def test_json_number_is_accepted(self):
        response = self.post(body(self.wh, self.variant, 5))
        self.assertEqual(response.status_code, 201)

    def test_below_zero_is_400(self):
        response = self.post(body(self.wh, self.variant, "-1"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("change", details(response))
        self.assertEqual(StockItem.objects.count(), 0)

    def test_zero_change_is_400(self):
        response = self.post(body(self.wh, self.variant, "0"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("change", details(response))

    def test_missing_change_is_400(self):
        data = body(self.wh, self.variant)
        del data["change"]
        response = self.post(data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("change", details(response))

    def test_unknown_field_is_400(self):
        response = self.post(body(self.wh, self.variant, price=1))
        self.assertEqual(response.status_code, 400)
        self.assertIn("price", details(response))

    def test_foreign_warehouse_is_400(self):
        _, other = make_store()
        foreign = make_warehouse(other, "Foreign")
        response = self.post(body(foreign, self.variant))
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))

    def test_central_warehouse_is_400(self):
        central = make_warehouse(None, "Central")
        response = self.post(body(central, self.variant))
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))

    def test_variant_not_in_store_is_400(self):
        response = self.post(body(self.wh, make_stock_variant()))
        self.assertEqual(response.status_code, 400)
        self.assertIn("variant_id", details(response))

    def test_unknown_variant_is_400(self):
        data = body(self.wh, self.variant)
        data["variant_id"] = 999999
        response = self.post(data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("variant_id", details(response))

    def test_anonymous_is_rejected(self):
        response = self.post(client=client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_stranger_gets_404(self):
        stranger, _ = make_store()
        self.assertEqual(self.post(client=client_for(stranger)).status_code, 404)

    def test_member_without_permission_gets_403(self):
        user, _ = add_member(self.store, [])
        self.assertEqual(self.post(client=client_for(user)).status_code, 403)

    def test_view_only_member_cannot_adjust(self):
        user, _ = add_member(self.store, [VIEW])
        self.assertEqual(self.post(client=client_for(user)).status_code, 403)

    def test_member_with_adjust_can_adjust(self):
        user, _ = add_member(self.store, [ADJUST])
        self.assertEqual(self.post(client=client_for(user)).status_code, 201)

    def test_patch_and_delete_are_405(self):
        url = adjust_url(self.store.pk)
        self.assertEqual(self.client.patch(url, {}, format="json").status_code, 405)
        self.assertEqual(self.client.delete(url).status_code, 405)

    def test_multipart_is_415(self):
        response = self.client.post(
            adjust_url(self.store.pk),
            body(self.wh, self.variant),
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)


class SellerStockListApiTests(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.central = make_warehouse(None, "Central")
        self.own = make_stock_item(self.wh, self.variant, self.store, 5)
        self.in_central = make_stock_item(self.central, self.variant, self.store, 2)
        other_variant = make_stock_variant()
        self.platform_row = make_stock_item(self.central, other_variant, None, 9)
        self.zero = make_stock_item(self.wh, other_variant, self.store, 0)
        _, other = make_store()
        make_stock_item(make_warehouse(other, "X"), self.variant, other, 4)

    def get(self, query="", client=None):
        return (client or self.client).get(f"{stock_url(self.store.pk)}{query}")

    def ids(self, response):
        return {row["id"] for row in response.data["results"]}

    def test_lists_own_and_central_rows_only(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response), {self.own.pk, self.in_central.pk})

    def test_response_is_paginated(self):
        response = self.get()
        self.assertEqual(response.data["count"], 2)
        for key in ("next", "previous", "results"):
            self.assertIn(key, response.data)

    def test_page_size_limits_results(self):
        response = self.get("?page_size=1")
        self.assertEqual(len(response.data["results"]), 1)
        self.assertIsNotNone(response.data["next"])

    def test_central_row_shows_name_and_address(self):
        rows = {r["id"]: r for r in self.get().data["results"]}
        warehouse = rows[self.in_central.pk]["warehouse"]
        self.assertTrue(warehouse["is_central"])
        self.assertEqual(warehouse["name"], "Central")
        self.assertEqual(warehouse["address"], ADDRESS["address"])
        self.assertEqual(warehouse["city"], ADDRESS["city"])

    def test_own_row_is_not_central(self):
        rows = {r["id"]: r for r in self.get().data["results"]}
        self.assertFalse(rows[self.own.pk]["warehouse"]["is_central"])

    def test_row_fields(self):
        row = self.get().data["results"][0]
        self.assertEqual(set(row), ITEM_FIELDS)

    def test_zero_rows_hidden_then_shown(self):
        self.assertNotIn(self.zero.pk, self.ids(self.get()))
        self.assertIn(self.zero.pk, self.ids(self.get("?include_zero=true")))

    def test_filter_by_warehouse(self):
        response = self.get(f"?warehouse_id={self.central.pk}")
        self.assertEqual(self.ids(response), {self.in_central.pk})

    def test_filter_by_variant(self):
        response = self.get(f"?variant_id={self.variant.pk}")
        self.assertEqual(self.ids(response), {self.own.pk, self.in_central.pk})

    def test_bad_filters_are_400(self):
        for query in ("warehouse_id=abc", "warehouse_id=0", "include_zero=maybe"):
            with self.subTest(query=query):
                self.assertEqual(self.get(f"?{query}").status_code, 400)

    def test_unknown_query_key_is_ignored(self):
        self.assertEqual(self.get("?foo=1").status_code, 200)

    def test_member_without_permission_gets_403(self):
        user, _ = add_member(self.store, [])
        self.assertEqual(self.get(client=client_for(user)).status_code, 403)

    def test_member_with_view_can_list(self):
        user, _ = add_member(self.store, [VIEW])
        self.assertEqual(self.get(client=client_for(user)).status_code, 200)

    def test_stranger_gets_404(self):
        stranger, _ = make_store()
        self.assertEqual(self.get(client=client_for(stranger)).status_code, 404)

    def test_anonymous_is_rejected(self):
        self.assertIn(self.get(client=client_for()).status_code, UNAUTHENTICATED)

    def test_post_on_list_is_405(self):
        response = self.client.post(stock_url(self.store.pk), {}, format="json")
        self.assertEqual(response.status_code, 405)