from apps.access.factories import add_member, add_platform_member, make_store, make_user
from apps.inventory.tests.warehouses.base import make_warehouse

from .api_base import UNAUTHENTICATED, SellerStockTestBase, client_for
from .base import make_movement, make_stock_item, make_stock_variant

MOVE = "inventory.movement.view"
STOCK_VIEW = "inventory.stock.view"
ROW_FIELDS = {
    "id", "kind", "kind_label", "is_platform", "change", "quantity_after",
    "reason", "warehouse", "variant", "owner_store_id", "actor_id",
    "created_at", "placement_sources",
}


def move_url(pk):
    return f"/api/v1/stores/{pk}/stock-movements/"


class SellerMovementApiTests(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.v2 = make_stock_variant()
        self.admin = make_user()
        self.item1 = make_stock_item(self.wh, self.variant, self.store, 5)
        self.item2 = make_stock_item(self.wh, self.v2, self.store, 5)
        self.m1 = make_movement(self.item1, kind="opening", actor=self.owner)
        self.m2 = make_movement(self.item2, kind="adjustment", actor=self.owner)
        self.m3 = make_movement(
            self.item1, kind="platform_adjustment", actor=self.admin
        )
        central = make_warehouse(None, "Central")
        platform_item = make_stock_item(central, self.variant, None, 5)
        self.platform_move = make_movement(
            platform_item, kind="platform_adjustment", actor=self.admin
        )

    def get(self, query="", client=None):
        return (client or self.client).get(f"{move_url(self.store.pk)}{query}")

    def ids(self, response):
        return [row["id"] for row in response.data["results"]]

    def test_newest_first_and_platform_rows_excluded(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.ids(response), [self.m3.pk, self.m2.pk, self.m1.pk])

    def test_response_is_paginated(self):
        response = self.get("?page_size=2")
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)
        self.assertIsNotNone(response.data["next"])

    def test_row_fields(self):
        self.assertEqual(set(self.get().data["results"][0]), ROW_FIELDS)

    def test_own_movement_shows_actor(self):
        rows = {r["id"]: r for r in self.get().data["results"]}
        self.assertEqual(rows[self.m1.pk]["actor_id"], self.owner.pk)
        self.assertFalse(rows[self.m1.pk]["is_platform"])

    def test_platform_adjustment_hides_admin(self):
        rows = {r["id"]: r for r in self.get().data["results"]}
        row = rows[self.m3.pk]
        self.assertIsNone(row["actor_id"])
        self.assertTrue(row["is_platform"])
        self.assertEqual(row["kind_label"], "اصلاح پلتفرم")

    def test_filters(self):
        self.assertEqual(self.ids(self.get("?kind=opening")), [self.m1.pk])
        self.assertEqual(
            self.ids(self.get(f"?variant_id={self.v2.pk}")), [self.m2.pk]
        )
        self.assertEqual(len(self.ids(self.get(f"?warehouse_id={self.wh.pk}"))), 3)

    def test_bad_filters_are_400(self):
        for query in ("kind=zzz", "variant_id=abc", "warehouse_id=0"):
            with self.subTest(query=query):
                self.assertEqual(self.get(f"?{query}").status_code, 400)

    def test_stock_view_alone_is_not_enough(self):
        user, _ = add_member(self.store, [STOCK_VIEW])
        self.assertEqual(self.get(client=client_for(user)).status_code, 403)

    def test_member_with_movement_view_can_list(self):
        user, _ = add_member(self.store, [MOVE])
        self.assertEqual(self.get(client=client_for(user)).status_code, 200)

    def test_stranger_gets_404(self):
        stranger, _ = make_store()
        self.assertEqual(self.get(client=client_for(stranger)).status_code, 404)

    def test_anonymous_is_rejected(self):
        self.assertIn(self.get(client=client_for()).status_code, UNAUTHENTICATED)

    def test_post_is_405(self):
        response = self.client.post(move_url(self.store.pk), {}, format="json")
        self.assertEqual(response.status_code, 405)


class AdminAdjustVisibleToSellerTests(SellerStockTestBase):
    def test_seller_sees_admin_adjustment_without_identity(self):
        staff, _ = add_platform_member(
            ["platform.inventory.stock.view", "platform.inventory.stock.adjust"]
        )
        posted = client_for(staff).post(
            "/api/v1/admin/stock/adjust/",
            {
                "warehouse_id": self.wh.pk,
                "variant_id": self.variant.pk,
                "change": "3",
                "owner_store_id": self.store.pk,
                "reason": "ثبت اولیه کالا",
            },
            format="json",
        )
        self.assertEqual(posted.status_code, 201)
        self.assertEqual(posted.data["actor_id"], staff.pk)
        row = self.client.get(move_url(self.store.pk)).data["results"][0]
        self.assertIsNone(row["actor_id"])
        self.assertTrue(row["is_platform"])
        self.assertEqual(row["kind_label"], "اصلاح پلتفرم")