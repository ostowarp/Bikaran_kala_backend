from decimal import Decimal

from apps.access.factories import add_platform_member, make_store, make_user
from apps.inventory.models import StockItem
from apps.inventory.tests.warehouses.base import make_warehouse

from .api_base import UNAUTHENTICATED, SellerStockTestBase, client_for, details
from .base import make_movement, make_stock_item, make_stock_variant

VIEW = "platform.inventory.stock.view"
ADJUST = "platform.inventory.stock.adjust"
MOVE = "platform.inventory.movement.view"
LIST_URL = "/api/v1/admin/stock/"
ADJUST_URL = "/api/v1/admin/stock/adjust/"
MOVE_URL = "/api/v1/admin/stock-movements/"
REASON = "ثبت اولیه کالا"


def admin_body(warehouse, variant, change="10", **extra):
    data = {
        "warehouse_id": warehouse.pk,
        "variant_id": variant.pk,
        "change": change,
        "reason": REASON,
    }
    data.update(extra)
    return data


class AdminStockBase(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.staff, _ = add_platform_member([VIEW, ADJUST, MOVE])
        self.admin_client = client_for(self.staff)
        self.central = make_warehouse(None, "Central")


class AdminStockListApiTests(AdminStockBase):
    def setUp(self):
        super().setUp()
        self.own = make_stock_item(self.wh, self.variant, self.store, 3)
        self.platform_row = make_stock_item(self.central, self.variant, None, 7)
        other_owner, self.other = make_store()
        self.foreign = make_stock_item(
            make_warehouse(self.other, "X"), self.variant, self.other, 4
        )

    def get(self, query="", client=None):
        return (client or self.admin_client).get(f"{LIST_URL}{query}")

    def ids(self, response):
        return {row["id"] for row in response.data["results"]}

    def test_lists_all_rows(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.ids(response),
            {self.own.pk, self.platform_row.pk, self.foreign.pk},
        )

    def test_filter_platform(self):
        self.assertEqual(self.ids(self.get("?owner=platform")), {self.platform_row.pk})

    def test_filter_store(self):
        self.assertEqual(self.ids(self.get(f"?store={self.other.pk}")), {self.foreign.pk})

    def test_owner_and_store_together_is_400(self):
        response = self.get(f"?owner=platform&store={self.store.pk}")
        self.assertEqual(response.status_code, 400)

    def test_bad_owner_or_store_is_400(self):
        for query in ("owner=foo", "store=999999", "store=abc"):
            with self.subTest(query=query):
                self.assertEqual(self.get(f"?{query}").status_code, 400)

    def test_zero_rows_hidden_then_shown(self):
        zero = make_stock_item(self.wh, make_stock_variant(), self.store, 0)
        self.assertNotIn(zero.pk, self.ids(self.get()))
        self.assertIn(zero.pk, self.ids(self.get("?include_zero=true")))

    def test_without_permission_gets_403(self):
        user, _ = add_platform_member([MOVE])
        self.assertEqual(self.get(client=client_for(user)).status_code, 403)

    def test_plain_user_gets_403(self):
        self.assertEqual(self.get(client=client_for(make_user())).status_code, 403)

    def test_anonymous_is_rejected(self):
        self.assertIn(self.get(client=client_for()).status_code, UNAUTHENTICATED)

    def test_post_on_list_is_405(self):
        response = self.admin_client.post(LIST_URL, {}, format="json")
        self.assertEqual(response.status_code, 405)


class AdminAdjustApiTests(AdminStockBase):
    def post(self, data=None, client=None):
        if data is None:
            data = admin_body(self.central, self.variant)
        return (client or self.admin_client).post(ADJUST_URL, data, format="json")

    def test_platform_row_is_platform_adjustment(self):
        response = self.post()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["kind"], "platform_adjustment")
        self.assertIsNone(response.data["owner_store_id"])
        self.assertEqual(response.data["actor_id"], self.staff.pk)
        self.assertIsNone(StockItem.objects.get().owner)

    def test_explicit_null_owner_is_platform(self):
        data = admin_body(self.central, self.variant, owner_store_id=None)
        self.assertEqual(self.post(data).status_code, 201)

    def test_seller_row_in_central(self):
        data = admin_body(self.central, self.variant, owner_store_id=self.store.pk)
        response = self.post(data)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["owner_store_id"], self.store.pk)

    def test_seller_row_in_seller_warehouse(self):
        data = admin_body(self.wh, self.variant, owner_store_id=self.store.pk)
        self.assertEqual(self.post(data).status_code, 201)

    def test_seller_owner_needs_store_product(self):
        data = admin_body(
            self.central, make_stock_variant(), owner_store_id=self.store.pk
        )
        response = self.post(data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("variant_id", details(response))

    def test_missing_reason_is_400(self):
        data = admin_body(self.central, self.variant)
        del data["reason"]
        response = self.post(data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("reason", details(response))

    def test_short_reason_is_400(self):
        response = self.post(admin_body(self.central, self.variant, reason="abc"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("reason", details(response))

    def test_unapproved_product_is_400(self):
        draft = make_stock_variant(status="draft")
        response = self.post(admin_body(self.central, draft))
        self.assertEqual(response.status_code, 400)
        self.assertIn("variant_id", details(response))

    def test_platform_owner_in_seller_warehouse_is_400(self):
        response = self.post(admin_body(self.wh, self.variant))
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))

    def test_below_zero_is_400(self):
        self.post(admin_body(self.central, self.variant, "2"))
        response = self.post(admin_body(self.central, self.variant, "-3"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("change", details(response))
        self.assertEqual(StockItem.objects.get().quantity, Decimal("2"))

    def test_unknown_owner_store_is_400(self):
        data = admin_body(self.central, self.variant, owner_store_id=999999)
        response = self.post(data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("owner_store_id", details(response))

    def test_unknown_field_is_400(self):
        response = self.post(admin_body(self.central, self.variant, price=1))
        self.assertEqual(response.status_code, 400)
        self.assertIn("price", details(response))

    def test_view_only_member_gets_403(self):
        user, _ = add_platform_member([VIEW])
        self.assertEqual(self.post(client=client_for(user)).status_code, 403)

    def test_anonymous_is_rejected(self):
        self.assertIn(self.post(client=client_for()).status_code, UNAUTHENTICATED)

    def test_patch_and_delete_are_405(self):
        client = self.admin_client
        self.assertEqual(client.patch(ADJUST_URL, {}, format="json").status_code, 405)
        self.assertEqual(client.delete(ADJUST_URL).status_code, 405)

    def test_multipart_is_415(self):
        response = self.admin_client.post(
            ADJUST_URL, admin_body(self.central, self.variant), format="multipart"
        )
        self.assertEqual(response.status_code, 415)


class AdminMovementApiTests(AdminStockBase):
    def setUp(self):
        super().setUp()
        seller_item = make_stock_item(self.wh, self.variant, self.store, 5)
        platform_item = make_stock_item(self.central, self.variant, None, 5)
        self.seller_move = make_movement(
            seller_item, kind="opening", actor=self.owner
        )
        self.platform_move = make_movement(
            platform_item, kind="platform_adjustment", actor=self.staff
        )

    def get(self, query="", client=None):
        return (client or self.admin_client).get(f"{MOVE_URL}{query}")

    def ids(self, response):
        return [row["id"] for row in response.data["results"]]

    def test_lists_all_newest_first_with_actor(self):
        response = self.get()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.ids(response), [self.platform_move.pk, self.seller_move.pk]
        )
        self.assertEqual(response.data["results"][0]["actor_id"], self.staff.pk)

    def test_filter_platform_and_store(self):
        self.assertEqual(
            self.ids(self.get("?owner=platform")), [self.platform_move.pk]
        )
        self.assertEqual(
            self.ids(self.get(f"?store={self.store.pk}")), [self.seller_move.pk]
        )

    def test_owner_and_store_together_is_400(self):
        response = self.get(f"?owner=platform&store={self.store.pk}")
        self.assertEqual(response.status_code, 400)

    def test_bad_kind_is_400(self):
        self.assertEqual(self.get("?kind=zzz").status_code, 400)

    def test_stock_view_alone_gets_403(self):
        user, _ = add_platform_member([VIEW])
        self.assertEqual(self.get(client=client_for(user)).status_code, 403)

    def test_anonymous_is_rejected(self):
        self.assertIn(self.get(client=client_for()).status_code, UNAUTHENTICATED)

    def test_post_is_405(self):
        self.assertEqual(
            self.admin_client.post(MOVE_URL, {}, format="json").status_code, 405
        )