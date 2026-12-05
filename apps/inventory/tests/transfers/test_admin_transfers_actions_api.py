"""Create and workflow actions of the admin transfer API."""

from decimal import Decimal

from apps.inventory.models import StockItem, StockTransfer, Warehouse
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.stock.base import make_stock_item, make_stock_variant
from apps.inventory.tests.transfers.test_admin_transfers_api import (
    LIST_URL,
    REASON,
    AdminApiBase,
)
from apps.inventory.tests.transfers.test_ship_receive_services import (
    R2S,
    S2P,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

NOTE = "یک عدد شکسته بود"
ACTIONS = ("approve", "reject", "ship", "receive")


def action_url(transfer_id, action):
    return f"{LIST_URL}{transfer_id}/{action}/"


class AdminCreateBase(AdminApiBase):
    def setUp(self):
        super().setUp()
        self.central2 = make_warehouse(None, "Central 2")
        make_stock_item(self.central, self.variant, owner=None, quantity=6)

    def body(self, quantity="4", **extra):
        data = {
            "kind": "platform_internal",
            "from_warehouse_id": self.central.pk,
            "to_warehouse_id": self.central2.pk,
            "lines": [
                {"variant_id": self.variant.pk, "quantity": quantity}
            ],
        }
        data.update(extra)
        return data

    def create(self, data, client=None):
        return (client or self.admin_client).post(
            LIST_URL, data, format="json"
        )

    def platform_qty(self, warehouse):
        return StockItem.objects.get(
            warehouse=warehouse, variant=self.variant, owner=None
        ).quantity

    def assert_untouched(self):
        self.assertEqual(StockTransfer.objects.count(), 0)
        self.assertEqual(len(self.moves()), 0)
        self.assertEqual(self.platform_qty(self.central), Decimal("6"))
        self.assertFalse(
            StockItem.objects.filter(warehouse=self.central2).exists()
        )

    def assert_rejected(self, response, key=None):
        self.assertEqual(response.status_code, 400)
        if key:
            self.assertIn(key, details(response))
        self.assert_untouched()


class AdminCreateTests(AdminCreateBase):
    def test_moves_stock_between_central_warehouses(self):
        response = self.create(self.body())
        self.assertEqual(response.status_code, 201)
        data = response.data
        self.assertEqual(data["kind"], "platform_internal")
        self.assertEqual(data["status"], "received")
        self.assertIsNone(data["owner_store_id"])
        self.assertEqual(data["requested_by_id"], self.admin.pk)
        self.assertEqual(data["received_by_id"], self.admin.pk)
        self.assertEqual(self.platform_qty(self.central), Decimal("2"))
        self.assertEqual(self.platform_qty(self.central2), Decimal("4"))
        kinds = [move.kind for move in self.moves()]
        self.assertEqual(kinds, ["transfer_out", "transfer_in"])

    def test_note_is_saved(self):
        response = self.create(self.body(note=NOTE))
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["note"], NOTE)

    def test_created_transfer_is_listed_for_the_platform(self):
        response = self.create(self.body())
        found = self.viewer_client.get(LIST_URL, {"owner": "platform"})
        self.assertEqual(found.status_code, 200)
        ids = {row["id"] for row in found.data["results"]}
        self.assertEqual(ids, {response.data["id"]})

    def test_view_only_member_is_forbidden(self):
        response = self.create(self.body(), self.viewer_client)
        self.assertEqual(response.status_code, 403)
        self.assert_untouched()

    def test_seller_owner_is_forbidden(self):
        response = self.create(self.body(), self.client)
        self.assertEqual(response.status_code, 403)
        self.assert_untouched()

    def test_anonymous_is_rejected(self):
        response = self.create(self.body(), client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)
        self.assert_untouched()

    def test_seller_warehouse_is_rejected(self):
        response = self.create(self.body(from_warehouse_id=self.wh.pk))
        self.assert_rejected(response, "from_warehouse_id")
        response = self.create(self.body(to_warehouse_id=self.wh.pk))
        self.assert_rejected(response, "to_warehouse_id")

    def test_unknown_warehouse_is_rejected(self):
        response = self.create(self.body(to_warehouse_id=999999))
        self.assert_rejected(response, "to_warehouse_id")

    def test_same_warehouse_is_rejected(self):
        response = self.create(
            self.body(to_warehouse_id=self.central.pk)
        )
        self.assert_rejected(response)

    def test_only_platform_internal_kind_is_allowed(self):
        for kind in ("seller_internal", "seller_to_platform",
                     "return_to_seller", "bogus"):
            response = self.create(self.body(kind=kind))
            self.assert_rejected(response, "kind")

    def test_unknown_field_is_rejected(self):
        response = self.create(self.body(owner_id=self.store.pk))
        self.assert_rejected(response)

    def test_multipart_is_415(self):
        response = self.admin_client.post(
            LIST_URL, {"kind": "platform_internal"}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)
        self.assert_untouched()

    def test_not_enough_stock_is_rejected(self):
        response = self.create(self.body(quantity="7"))
        self.assert_rejected(response)

    def test_duplicate_variant_is_rejected(self):
        data = self.body()
        data["lines"] = data["lines"] * 2
        self.assert_rejected(self.create(data), "lines")

    def test_unknown_variant_is_rejected(self):
        data = self.body()
        data["lines"][0]["variant_id"] = 999999
        self.assert_rejected(self.create(data), "lines")

    def test_empty_lines_are_rejected(self):
        self.assert_rejected(self.create(self.body(lines=[])), "lines")


class AdminActionBase(AdminApiBase):
    def post(self, transfer_id, action, data=None, client=None):
        body = {} if data is None else data
        return (client or self.admin_client).post(
            action_url(transfer_id, action), body, format="json"
        )

    def shipped_to_platform(self):
        self.stock(self.wh, 10)
        return self.shipped(S2P)

    def receive_body(self, quantity, note=None, variant=None):
        body = {
            "lines": [
                {
                    "variant_id": (variant or self.variant).pk,
                    "quantity": quantity,
                }
            ]
        }
        if note is not None:
            body["discrepancy_note"] = note
        return body

    def assert_rejected(self, response, transfer, status, key=None):
        self.assertEqual(response.status_code, 400)
        if key:
            self.assertIn(key, details(response))
        self.assertEqual(self.reload(transfer).status, status)


class AdminApproveRejectTests(AdminActionBase):
    def test_approve_both_kinds(self):
        for kind in (S2P, R2S):
            transfer = self.requested(kind)
            response = self.post(transfer.pk, "approve")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data["status"], "approved")
            self.assertEqual(response.data["approved_by_id"], self.admin.pk)
            self.assertEqual(self.reload(transfer).status, "approved")

    def test_reject_with_reason(self):
        transfer = self.requested()
        response = self.post(transfer.pk, "reject", {"reason": REASON})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "rejected")
        self.assertEqual(response.data["rejection_reason"], REASON)
        self.assertEqual(response.data["rejected_by_id"], self.admin.pk)
        self.assertEqual(self.reload(transfer).status, "rejected")

    def test_reject_needs_a_long_enough_reason(self):
        transfer = self.requested()
        for body in ({}, {"reason": ""}, {"reason": "کم"}):
            response = self.post(transfer.pk, "reject", body)
            self.assert_rejected(response, transfer, "requested", "reason")

    def test_reject_refuses_unknown_field(self):
        transfer = self.requested()
        body = {"reason": REASON, "x": 1}
        response = self.post(transfer.pk, "reject", body)
        self.assert_rejected(response, transfer, "requested")

    def test_approve_refuses_any_body(self):
        transfer = self.requested()
        for body in ({"x": 1}, ["x"]):
            response = self.post(transfer.pk, "approve", body)
            self.assert_rejected(response, transfer, "requested")

    def test_approve_twice_is_rejected(self):
        transfer = self.approved(S2P)
        response = self.post(transfer.pk, "approve")
        self.assert_rejected(response, transfer, "approved", "status")

    def test_approve_after_reject_is_rejected(self):
        transfer = self.requested()
        self.post(transfer.pk, "reject", {"reason": REASON})
        response = self.post(transfer.pk, "approve")
        self.assert_rejected(response, transfer, "rejected", "status")

    def test_reject_after_approve_is_rejected(self):
        transfer = self.approved(S2P)
        response = self.post(transfer.pk, "reject", {"reason": REASON})
        self.assert_rejected(response, transfer, "approved", "status")


class AdminShipTests(AdminActionBase):
    def test_platform_ships_a_return(self):
        self.stock(self.central, 10)
        transfer = self.approved(R2S)
        response = self.post(transfer.pk, "ship")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "shipped")
        self.assertEqual(response.data["shipped_by_id"], self.admin.pk)
        self.assertEqual(self.qty(self.central), Decimal("5"))
        self.assertEqual(
            [move.kind for move in self.moves()], ["transfer_out"]
        )

    def test_platform_cannot_ship_a_seller_transfer(self):
        self.stock(self.wh, 10)
        transfer = self.approved(S2P)
        response = self.post(transfer.pk, "ship")
        self.assert_rejected(response, transfer, "approved", "status")
        self.assertEqual(self.qty(self.wh), Decimal("10"))

    def test_ship_needs_approval(self):
        self.stock(self.central, 10)
        transfer = self.requested(R2S)
        response = self.post(transfer.pk, "ship")
        self.assert_rejected(response, transfer, "requested", "status")

    def test_ship_without_stock_is_rejected(self):
        transfer = self.approved(R2S)
        response = self.post(transfer.pk, "ship")
        self.assert_rejected(response, transfer, "approved")
        self.assertFalse(self.has_item(self.central))

    def test_ship_refuses_any_body(self):
        self.stock(self.central, 10)
        transfer = self.approved(R2S)
        response = self.post(transfer.pk, "ship", {"x": 1})
        self.assert_rejected(response, transfer, "approved")
        self.assertEqual(self.qty(self.central), Decimal("10"))


class AdminReceiveTests(AdminActionBase):
    def test_full_receive_without_body(self):
        transfer = self.shipped_to_platform()
        response = self.post(transfer.pk, "receive")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "received")
        self.assertEqual(response.data["received_by_id"], self.admin.pk)
        self.assertEqual(self.qty(self.central), Decimal("5"))
        self.assertEqual(self.qty(self.wh), Decimal("5"))

    def test_receive_less_with_a_note(self):
        transfer = self.shipped_to_platform()
        body = self.receive_body("4", NOTE)
        response = self.post(transfer.pk, "receive", body)
        self.assertEqual(response.status_code, 200)
        saved = self.reload(transfer)
        self.assertEqual(saved.status, "received")
        self.assertEqual(saved.discrepancy_note, NOTE)
        self.assertEqual(self.qty(self.central), Decimal("4"))
        self.assertEqual(self.qty(self.wh), Decimal("5"))

    def test_receive_nothing_moves_no_stock(self):
        transfer = self.shipped_to_platform()
        body = self.receive_body("0", NOTE)
        response = self.post(transfer.pk, "receive", body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.reload(transfer).status, "received")
        self.assertFalse(self.has_item(self.central))
        self.assertEqual(self.moves("transfer_in"), [])

    def test_less_without_a_note_is_rejected(self):
        transfer = self.shipped_to_platform()
        response = self.post(
            transfer.pk, "receive", self.receive_body("4")
        )
        self.assert_rejected(
            response, transfer, "shipped", "discrepancy_note"
        )
        self.assertFalse(self.has_item(self.central))

    def test_more_than_sent_is_rejected(self):
        transfer = self.shipped_to_platform()
        response = self.post(
            transfer.pk, "receive", self.receive_body("6", NOTE)
        )
        self.assert_rejected(response, transfer, "shipped", "lines")
        self.assertFalse(self.has_item(self.central))

    def test_variant_outside_the_seller_is_rejected(self):
        transfer = self.shipped_to_platform()
        body = self.receive_body("5", variant=make_stock_variant())
        response = self.post(transfer.pk, "receive", body)
        self.assert_rejected(response, transfer, "shipped", "lines")

    def test_duplicate_line_is_rejected(self):
        transfer = self.shipped_to_platform()
        body = self.receive_body("2", NOTE)
        body["lines"] = body["lines"] * 2
        response = self.post(transfer.pk, "receive", body)
        self.assert_rejected(response, transfer, "shipped")

    def test_receive_before_ship_is_rejected(self):
        transfer = self.approved(S2P)
        response = self.post(transfer.pk, "receive")
        self.assert_rejected(response, transfer, "approved", "status")

    def test_platform_cannot_receive_a_return(self):
        self.stock(self.central, 10)
        transfer = self.shipped(R2S)
        response = self.post(transfer.pk, "receive")
        self.assert_rejected(response, transfer, "shipped", "status")

    def test_inactive_target_keeps_transfer_shipped(self):
        transfer = self.shipped_to_platform()
        Warehouse.objects.filter(pk=self.central.pk).update(is_active=False)
        response = self.post(transfer.pk, "receive")
        self.assert_rejected(response, transfer, "shipped", "warehouse_id")

    def test_receive_twice_is_rejected(self):
        transfer = self.shipped_to_platform()
        self.post(transfer.pk, "receive")
        response = self.post(transfer.pk, "receive")
        self.assert_rejected(response, transfer, "received", "status")
        self.assertEqual(self.qty(self.central), Decimal("5"))


class AdminActionAccessTests(AdminActionBase):
    def test_anonymous_is_rejected(self):
        transfer = self.requested()
        anonymous = client_for()
        for action in ACTIONS:
            response = self.post(transfer.pk, action, client=anonymous)
            self.assertIn(response.status_code, UNAUTHENTICATED, action)
        self.assertEqual(self.reload(transfer).status, "requested")

    def test_view_only_member_is_forbidden(self):
        transfer = self.requested()
        for action in ACTIONS:
            response = self.post(
                transfer.pk, action, client=self.viewer_client
            )
            self.assertEqual(response.status_code, 403, action)
        self.assertEqual(self.reload(transfer).status, "requested")

    def test_seller_owner_is_forbidden(self):
        transfer = self.requested()
        for action in ACTIONS:
            response = self.post(transfer.pk, action, client=self.client)
            self.assertEqual(response.status_code, 403, action)
        self.assertEqual(self.reload(transfer).status, "requested")

    def test_unknown_transfer_is_404(self):
        for action in ACTIONS:
            self.assertEqual(self.post(999999, action).status_code, 404)

    def test_permission_is_checked_before_existence(self):
        for action in ACTIONS:
            response = self.post(999999, action, client=self.viewer_client)
            self.assertEqual(response.status_code, 403, action)

    def test_multipart_is_415(self):
        transfer = self.requested()
        for action in ACTIONS:
            response = self.admin_client.post(
                action_url(transfer.pk, action), {"x": "1"},
                format="multipart",
            )
            self.assertEqual(response.status_code, 415, action)
        self.assertEqual(self.reload(transfer).status, "requested")

    def test_wrong_methods_are_405(self):
        transfer = self.requested()
        for action in ACTIONS:
            url = action_url(transfer.pk, action)
            for method in ("get", "put", "patch", "delete"):
                response = getattr(self.admin_client, method)(url)
                self.assertEqual(response.status_code, 405, (action, method))