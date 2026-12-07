"""Platform admin API of stocktakes: start a count (POST on the list)."""

from decimal import Decimal

from apps.access.factories import add_platform_member, make_store, make_user
from apps.core.models import AuditLog
from apps.inventory.models import Stocktake
from apps.inventory.stocktakes import services
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.stock.base import (
    make_stock_item,
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.stocktakes.flow_base import StocktakeFlowBase
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

ADJUST = "platform.inventory.stock.adjust"
VIEW = "platform.inventory.stock.view"
LIST_URL = "/api/v1/admin/stocktakes/"
MISSING_ID = 999999


def seller_list_url(store_id):
    return f"/api/v1/stores/{store_id}/stocktakes/"


class AdminStocktakeCreateApiTests(StocktakeFlowBase):
    """Seller warehouse: 10 of variant, 4 of second. Central: platform 5,
    and 3 of another store's variant."""

    def setUp(self):
        super().setUp()
        self.staff, _ = add_platform_member([ADJUST])
        self.admin_client = client_for(self.staff)
        self.second = self.extra_variant()
        self.stock(self.wh, "10")
        self.stock(self.wh, "4", self.second)
        self.platform_stock(self.central, "5")
        self.other_owner, self.other_store = make_store()
        self.other_variant = make_stock_variant()
        make_store_product(
            self.other_store, self.other_variant, self.other_owner
        )
        make_stock_item(
            self.central,
            self.other_variant,
            owner=self.other_store,
            quantity=3,
        )

    def post(self, body, client=None):
        return (client or self.admin_client).post(
            LIST_URL, body, format="json"
        )

    def body(self, kind="full", warehouse=None, **extra):
        data = {"warehouse_id": (warehouse or self.wh).pk, "kind": kind}
        data.update(extra)
        return data

    def assert_rejected(self, response, field):
        self.assertEqual(response.status_code, 400)
        self.assertIn(field, details(response))
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_full_of_a_seller_warehouse(self):
        response = self.post(self.body())
        self.assertEqual(response.status_code, 201)
        stocktake = Stocktake.objects.get()
        self.assertEqual(stocktake.warehouse_id, self.wh.pk)
        self.assertEqual(response.data["id"], stocktake.pk)
        self.assertEqual(response.data["status"], "counting")
        self.assertEqual(response.data["created_by_id"], self.staff.pk)
        self.assertEqual(response.data["line_count"], 2)
        owners = set(stocktake.lines.values_list("owner_id", flat=True))
        self.assertEqual(owners, {self.store.pk})

    def test_full_of_the_central_warehouse(self):
        response = self.post(self.body(warehouse=self.central))
        self.assertEqual(response.status_code, 201)
        stocktake = Stocktake.objects.get()
        self.assertEqual(response.data["line_count"], 2)
        owners = set(stocktake.lines.values_list("owner_id", flat=True))
        self.assertEqual(owners, {None, self.other_store.pk})

    def test_partial_central_line_without_owner_is_the_platform(self):
        body = self.body(
            "partial",
            self.central,
            lines=[{"variant_id": self.variant.pk}],
        )
        response = self.post(body)
        self.assertEqual(response.status_code, 201)
        line = Stocktake.objects.get().lines.get()
        self.assertIsNone(line.owner_id)
        self.assertEqual(line.expected_quantity, Decimal("5"))

    def test_partial_central_line_with_an_owner(self):
        body = self.body(
            "partial",
            self.central,
            lines=[
                {
                    "variant_id": self.other_variant.pk,
                    "owner_store_id": self.other_store.pk,
                }
            ],
        )
        response = self.post(body)
        self.assertEqual(response.status_code, 201)
        line = Stocktake.objects.get().lines.get()
        self.assertEqual(line.owner_id, self.other_store.pk)
        self.assertEqual(line.expected_quantity, Decimal("3"))

    def test_partial_seller_line_without_owner_is_that_seller(self):
        body = self.body("partial", lines=[{"variant_id": self.variant.pk}])
        response = self.post(body)
        self.assertEqual(response.status_code, 201)
        line = Stocktake.objects.get().lines.get()
        self.assertEqual(line.owner_id, self.store.pk)
        self.assertEqual(line.expected_quantity, Decimal("10"))

    def test_partial_seller_line_with_the_same_owner(self):
        body = self.body(
            "partial",
            lines=[
                {
                    "variant_id": self.variant.pk,
                    "owner_store_id": self.store.pk,
                }
            ],
        )
        response = self.post(body)
        self.assertEqual(response.status_code, 201)
        line = Stocktake.objects.get().lines.get()
        self.assertEqual(line.owner_id, self.store.pk)

    def test_partial_seller_line_with_another_owner_gets_400(self):
        body = self.body(
            "partial",
            lines=[
                {
                    "variant_id": self.variant.pk,
                    "owner_store_id": self.other_store.pk,
                }
            ],
        )
        self.assert_rejected(self.post(body), "lines")

    def test_partial_line_without_a_stock_row_expects_zero(self):
        body = self.body(
            "partial",
            self.central,
            lines=[{"variant_id": self.second.pk}],
        )
        response = self.post(body)
        self.assertEqual(response.status_code, 201)
        line = Stocktake.objects.get().lines.get()
        self.assertIsNone(line.owner_id)
        self.assertEqual(line.expected_quantity, Decimal("0"))

    def test_same_variant_and_owner_twice_gets_400(self):
        line = {"variant_id": self.variant.pk}
        body = self.body("partial", self.central, lines=[line, line])
        self.assert_rejected(self.post(body), "lines")

    def test_empty_owner_and_same_seller_owner_are_duplicates(self):
        lines = [
            {"variant_id": self.variant.pk},
            {
                "variant_id": self.variant.pk,
                "owner_store_id": self.store.pk,
            },
        ]
        body = self.body("partial", lines=lines)
        self.assert_rejected(self.post(body), "lines")

    def test_note_is_saved(self):
        response = self.post(self.body(note="quarterly count"))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(Stocktake.objects.get().note, "quarterly count")

    def test_response_is_the_detail_of_the_new_stocktake(self):
        response = self.post(self.body())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["line_count"], 2)
        self.assertEqual(response.data["counted_count"], 0)
        self.assertEqual(response.data["discrepancy_count"], 0)

    def test_seller_sees_platform_creator_as_none(self):
        response = self.post(self.body())
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["created_by_id"], self.staff.pk)
        rows = self.client.get(seller_list_url(self.store.pk)).data["results"]
        self.assertEqual([row["id"] for row in rows], [response.data["id"]])
        self.assertIsNone(rows[0]["created_by_id"])

    def test_audit_log_of_a_seller_warehouse(self):
        response = self.post(self.body())
        log = AuditLog.objects.get(action=services.STARTED)
        self.assertEqual(log.actor_id, self.staff.pk)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.metadata["stocktake_id"], response.data["id"])

    def test_audit_log_of_the_central_warehouse(self):
        response = self.post(self.body(warehouse=self.central))
        log = AuditLog.objects.get(action=services.STARTED)
        self.assertEqual(log.actor_id, self.staff.pk)
        self.assertIsNone(log.store_id)
        self.assertEqual(log.metadata["stocktake_id"], response.data["id"])

    def test_open_platform_stocktake_blocks_the_seller(self):
        self.assertEqual(self.post(self.body()).status_code, 201)
        response = self.client.post(
            seller_list_url(self.store.pk), self.body(), format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))
        self.assertEqual(Stocktake.objects.count(), 1)

    def test_open_seller_stocktake_blocks_the_platform(self):
        self.start("full")
        response = self.post(self.body())
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))
        self.assertEqual(Stocktake.objects.count(), 1)

    def test_second_open_stocktake_of_the_central_warehouse_gets_400(self):
        body = self.body(warehouse=self.central)
        self.assertEqual(self.post(body).status_code, 201)
        response = self.post(body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))
        self.assertEqual(Stocktake.objects.count(), 1)

    def test_unknown_warehouse_gets_400(self):
        body = self.body()
        body["warehouse_id"] = MISSING_ID
        self.assert_rejected(self.post(body), "warehouse_id")

    def test_bad_warehouse_id_gets_400(self):
        body = self.body()
        body["warehouse_id"] = "abc"
        self.assert_rejected(self.post(body), "warehouse_id")

    def test_missing_warehouse_id_and_kind_get_400(self):
        response = self.post({})
        self.assertEqual(response.status_code, 400)
        self.assertIn("warehouse_id", details(response))
        self.assertIn("kind", details(response))

    def test_bad_kind_gets_400(self):
        self.assert_rejected(self.post(self.body(kind="other")), "kind")

    def test_unknown_variant_gets_400(self):
        body = self.body("partial", lines=[{"variant_id": MISSING_ID}])
        self.assert_rejected(self.post(body), "lines")

    def test_unknown_owner_store_gets_400(self):
        lines = [
            {"variant_id": self.variant.pk, "owner_store_id": MISSING_ID}
        ]
        body = self.body("partial", self.central, lines=lines)
        self.assert_rejected(self.post(body), "lines")

    def test_full_with_lines_gets_400(self):
        body = self.body("full", lines=[{"variant_id": self.variant.pk}])
        self.assert_rejected(self.post(body), "lines")

    def test_partial_without_lines_gets_400(self):
        self.assert_rejected(self.post(self.body("partial")), "lines")

    def test_partial_over_the_limit_gets_400(self):
        lines = [{"variant_id": self.variant.pk}] * 501
        body = self.body("partial", lines=lines)
        self.assert_rejected(self.post(body), "lines")

    def test_bad_lines_shape_gets_400(self):
        body = self.body("partial", lines="x")
        self.assert_rejected(self.post(body), "lines")

    def test_bad_note_gets_400(self):
        self.assert_rejected(self.post(self.body(note=[])), "note")

    def test_full_of_an_empty_warehouse_gets_400(self):
        empty = make_warehouse(self.store, "Empty")
        body = self.body(warehouse=empty)
        self.assert_rejected(self.post(body), "lines")

    def test_unknown_field_gets_400(self):
        response = self.post(self.body(bogus=1))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_unknown_field_in_a_line_gets_400(self):
        lines = [{"variant_id": self.variant.pk, "bogus": 1}]
        response = self.post(self.body("partial", lines=lines))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_view_only_staff_gets_403(self):
        viewer, _ = add_platform_member([VIEW])
        response = self.post(self.body(), client=client_for(viewer))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_store_owner_gets_403(self):
        response = self.post(self.body(), client=self.client)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_plain_user_gets_403(self):
        response = self.post(self.body(), client=client_for(make_user()))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_permission_is_checked_before_the_body(self):
        viewer, _ = add_platform_member([VIEW])
        response = self.post({"bogus": 1}, client=client_for(viewer))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_is_rejected(self):
        response = self.post(self.body(), client=client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)
        self.assertEqual(Stocktake.objects.count(), 0)

    def test_multipart_gets_415(self):
        body = {"warehouse_id": self.wh.pk, "kind": "full"}
        response = self.admin_client.post(
            LIST_URL, body, format="multipart"
        )
        self.assertEqual(response.status_code, 415)

    def test_other_methods_are_not_allowed(self):
        for method in ("put", "patch", "delete"):
            call = getattr(self.admin_client, method)
            response = call(LIST_URL, {}, format="json")
            self.assertEqual(response.status_code, 405)