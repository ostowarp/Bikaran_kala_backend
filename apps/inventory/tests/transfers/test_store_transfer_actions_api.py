"""Workflow actions (cancel, ship, receive) of the seller transfer API."""

from apps.access.factories import make_store
from apps.inventory.models import Warehouse
from apps.inventory.tests.stock.api_base import details
from apps.inventory.tests.stock.base import (
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.transfers.test_ship_receive_services import (
    R2S,
    S2P,
    FlowBase,
)
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services

INTERNAL = "seller_internal"
NOTE = "دو عدد شکسته بود"
BAD_BODIES = ({"x": 1}, ["x"])


def action_url(store_id, transfer_id, action):
    return f"/api/v1/stores/{store_id}/transfers/{transfer_id}/{action}/"


class ActionBase(FlowBase):
    def requested(self, kind=S2P):
        if kind == S2P:
            source, target = self.wh, self.central
        else:
            source, target = self.central, self.wh
        return services.request_transfer(
            actor=self.owner, kind=kind,
            from_warehouse=source, to_warehouse=target, owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )

    def act(self, transfer, action, data=None, client=None):
        url = action_url(self.store.pk, transfer.pk, action)
        body = {} if data is None else data
        return (client or self.client).post(url, body, format="json")

    def sent_back(self):
        """A return_to_seller transfer on its way to the seller."""
        self.stock(self.central, 10)
        return self.shipped(R2S)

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

    def assert_rejected(self, response, key, transfer, status):
        self.assertEqual(response.status_code, 400)
        self.assertIn(key, details(response))
        self.assertEqual(self.reload(transfer).status, status)


class CancelTests(ActionBase):
    def test_seller_cancels_a_requested_transfer(self):
        for kind in (S2P, R2S):
            with self.subTest(kind=kind):
                transfer = self.requested(kind)
                response = self.act(transfer, "cancel")
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.data["status"], "cancelled")
                self.assertEqual(
                    response.data["cancelled_by_id"], self.owner.pk
                )
                self.assertEqual(self.reload(transfer).status, "cancelled")

    def test_cancel_after_approval_is_rejected(self):
        transfer = self.approved(S2P)
        response = self.act(transfer, "cancel")
        self.assert_rejected(response, "status", transfer, "approved")

    def test_cancel_rejects_any_body(self):
        transfer = self.requested(S2P)
        for body in BAD_BODIES:
            with self.subTest(body=body):
                response = self.act(transfer, "cancel", body)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.reload(transfer).status, "requested")

    def test_second_cancel_is_rejected(self):
        transfer = self.requested(S2P)
        self.assertEqual(self.act(transfer, "cancel").status_code, 200)
        response = self.act(transfer, "cancel")
        self.assert_rejected(response, "status", transfer, "cancelled")


class ShipTests(ActionBase):
    def test_ship_takes_stock_out_of_the_source(self):
        self.stock(self.wh, 10)
        transfer = self.approved(S2P)
        before = len(self.moves())
        response = self.act(transfer, "ship")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "shipped")
        self.assertEqual(response.data["shipped_by_id"], self.owner.pk)
        self.assertIsNone(response.data["approved_by_id"])
        self.assertEqual(self.qty(self.wh), 5)
        self.assertEqual(len(self.moves()), before + 1)
        self.assertEqual(self.reload(transfer).status, "shipped")

    def test_ship_with_low_stock_is_rejected(self):
        self.stock(self.wh, 3)
        transfer = self.approved(S2P)
        before = len(self.moves())
        response = self.act(transfer, "ship")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.reload(transfer).status, "approved")
        self.assertEqual(self.qty(self.wh), 3)
        self.assertEqual(len(self.moves()), before)

    def test_seller_cannot_ship_for_the_platform(self):
        self.stock(self.central, 10)
        transfer = self.approved(R2S)
        response = self.act(transfer, "ship")
        self.assert_rejected(response, "status", transfer, "approved")
        self.assertEqual(self.qty(self.central), 10)

    def test_ship_before_approval_is_rejected(self):
        self.stock(self.wh, 10)
        transfer = self.requested(S2P)
        response = self.act(transfer, "ship")
        self.assert_rejected(response, "status", transfer, "requested")
        self.assertEqual(self.qty(self.wh), 10)

    def test_ship_rejects_any_body(self):
        self.stock(self.wh, 10)
        transfer = self.approved(S2P)
        for body in BAD_BODIES:
            with self.subTest(body=body):
                response = self.act(transfer, "ship", body)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.reload(transfer).status, "approved")
        self.assertEqual(self.qty(self.wh), 10)

    def test_second_ship_does_not_take_stock_again(self):
        self.stock(self.wh, 10)
        transfer = self.shipped(S2P)
        before = len(self.moves())
        response = self.act(transfer, "ship")
        self.assert_rejected(response, "status", transfer, "shipped")
        self.assertEqual(self.qty(self.wh), 5)
        self.assertEqual(len(self.moves()), before)


class ReceiveTests(ActionBase):
    def test_receive_everything_without_body(self):
        transfer = self.sent_back()
        before = len(self.moves())
        response = self.act(transfer, "receive")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "received")
        self.assertEqual(response.data["received_by_id"], self.owner.pk)
        self.assertIsNone(response.data["approved_by_id"])
        self.assertIsNone(response.data["shipped_by_id"])
        self.assertEqual(self.qty(self.wh), 5)
        self.assertEqual(len(self.moves()), before + 1)
        line = self.reload(transfer).lines.get()
        self.assertEqual(line.quantity_received, 5)

    def test_receive_less_with_a_note(self):
        transfer = self.sent_back()
        response = self.act(
            transfer, "receive", self.receive_body("3", NOTE)
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "received")
        self.assertEqual(response.data["discrepancy_note"], NOTE)
        self.assertEqual(self.qty(self.wh), 3)
        line = self.reload(transfer).lines.get()
        self.assertEqual(line.quantity_sent, 5)
        self.assertEqual(line.quantity_received, 3)

    def test_receive_less_without_a_note_is_rejected(self):
        transfer = self.sent_back()
        response = self.act(transfer, "receive", self.receive_body("3"))
        self.assert_rejected(
            response, "discrepancy_note", transfer, "shipped"
        )
        self.assertFalse(self.has_item(self.wh))

    def test_receive_more_than_sent_is_rejected(self):
        transfer = self.sent_back()
        response = self.act(
            transfer, "receive", self.receive_body("6", NOTE)
        )
        self.assert_rejected(response, "lines", transfer, "shipped")
        self.assertFalse(self.has_item(self.wh))

    def test_receive_zero_makes_no_movement(self):
        transfer = self.sent_back()
        before = len(self.moves())
        response = self.act(
            transfer, "receive",
            self.receive_body("0", "کالا نرسید و گم شد"),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "received")
        self.assertEqual(len(self.moves()), before)
        line = self.reload(transfer).lines.get()
        self.assertEqual(line.quantity_received, 0)

    def test_duplicate_variant_is_rejected(self):
        transfer = self.sent_back()
        pk = self.variant.pk
        body = {
            "lines": [
                {"variant_id": pk, "quantity": "2"},
                {"variant_id": pk, "quantity": "3"},
            ]
        }
        response = self.act(transfer, "receive", body)
        self.assert_rejected(response, "lines", transfer, "shipped")
        self.assertFalse(self.has_item(self.wh))

    def test_seller_cannot_receive_for_the_platform(self):
        self.stock(self.wh, 10)
        transfer = self.shipped(S2P)
        response = self.act(transfer, "receive")
        self.assert_rejected(response, "status", transfer, "shipped")
        self.assertFalse(self.has_item(self.central))

    def test_inactive_target_keeps_the_transfer_shipped(self):
        transfer = self.sent_back()
        Warehouse.objects.filter(pk=self.wh.pk).update(is_active=False)
        response = self.act(transfer, "receive")
        self.assert_rejected(response, "warehouse_id", transfer, "shipped")
        self.assertFalse(self.has_item(self.wh))

    def test_variant_of_another_store_is_rejected(self):
        transfer = self.sent_back()
        other_owner, other_store = make_store()
        foreign = make_stock_variant()
        make_store_product(other_store, foreign, other_owner)
        response = self.act(
            transfer, "receive", self.receive_body("1", variant=foreign)
        )
        self.assert_rejected(response, "lines", transfer, "shipped")

    def test_variant_not_in_the_transfer_is_rejected(self):
        transfer = self.sent_back()
        extra = self.extra_variant()
        response = self.act(
            transfer, "receive", self.receive_body("1", variant=extra)
        )
        self.assert_rejected(response, "lines", transfer, "shipped")

    def test_every_line_must_be_listed_or_none(self):
        second = self.extra_variant()
        self.stock(self.central, 10)
        self.stock(self.central, 10, second)
        transfer = self.shipped(
            R2S,
            lines=[
                {"variant": self.variant, "quantity": "5"},
                {"variant": second, "quantity": "4"},
            ],
        )
        response = self.act(transfer, "receive", self.receive_body("5"))
        self.assert_rejected(response, "lines", transfer, "shipped")

        response = self.act(transfer, "receive")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.qty(self.wh), 5)
        self.assertEqual(self.qty(self.wh, second), 4)

    def test_unknown_fields_are_rejected(self):
        transfer = self.sent_back()
        line = {"variant_id": self.variant.pk, "quantity": "5"}
        bodies = (
            {"x": 1},
            ["x"],
            {"lines": [line], "price": "1"},
            {"lines": [{**line, "price": "1"}]},
        )
        for body in bodies:
            with self.subTest(body=body):
                response = self.act(transfer, "receive", body)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self.reload(transfer).status, "shipped")
        self.assertFalse(self.has_item(self.wh))

    def test_receive_before_shipping_is_rejected(self):
        self.stock(self.central, 10)
        transfer = self.approved(R2S)
        response = self.act(transfer, "receive")
        self.assert_rejected(response, "status", transfer, "approved")


class InstantTransferTests(ActionBase):
    def test_instant_transfer_has_no_steps(self):
        self.stock(self.wh, 10)
        transfer = services.create_instant_transfer(
            actor=self.owner, kind=INTERNAL,
            from_warehouse=self.wh,
            to_warehouse=make_warehouse(self.store, "Second"),
            owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )
        status = self.reload(transfer).status
        moves = len(self.moves())
        for action in ("cancel", "ship", "receive"):
            with self.subTest(action=action):
                response = self.act(transfer, action)
                self.assert_rejected(response, "status", transfer, status)
        self.assertEqual(len(self.moves()), moves)