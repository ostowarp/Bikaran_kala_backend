"""What a seller sees as the actor of transfer movements."""
from apps.inventory.models import StockMovement
from apps.inventory.stock.serializers import StockMovementSerializer
from apps.inventory.tests.transfers.test_ship_receive_services import (
    R2S, S2P, FlowBase,
)
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services

KIND = StockMovement.Kind


class MovementVisibilityTests(FlowBase):
    def seller_rows(self):
        url = f"/api/v1/stores/{self.store.pk}/stock-movements/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return {row["id"]: row for row in response.data["results"]}

    def movement(self, kind, warehouse):
        return StockMovement.objects.get(
            kind=kind, stock_item__warehouse=warehouse
        )

    def run_flow(self, kind):
        source = self.wh if kind == S2P else self.central
        self.stock(source, 10)
        transfer = self.approved(kind)
        self.ship(transfer)
        self.receive(transfer)
        return transfer

    def test_admin_receive_into_central_is_hidden(self):
        self.run_flow(S2P)
        movement = self.movement(KIND.TRANSFER_IN, self.central)
        self.assertEqual(movement.actor_id, self.admin.pk)
        self.assertIsNone(self.seller_rows()[movement.pk]["actor_id"])

    def test_seller_ship_from_own_warehouse_is_visible(self):
        self.run_flow(S2P)
        movement = self.movement(KIND.TRANSFER_OUT, self.wh)
        row = self.seller_rows()[movement.pk]
        self.assertEqual(row["actor_id"], self.owner.pk)

    def test_admin_ship_from_central_is_hidden(self):
        self.run_flow(R2S)
        movement = self.movement(KIND.TRANSFER_OUT, self.central)
        self.assertEqual(movement.actor_id, self.admin.pk)
        self.assertIsNone(self.seller_rows()[movement.pk]["actor_id"])

    def test_seller_receive_into_own_warehouse_is_visible(self):
        self.run_flow(R2S)
        movement = self.movement(KIND.TRANSFER_IN, self.wh)
        row = self.seller_rows()[movement.pk]
        self.assertEqual(row["actor_id"], self.owner.pk)

    def test_seller_internal_transfer_is_visible(self):
        second = make_warehouse(self.store, "Second")
        self.stock(self.wh, 10)
        services.create_instant_transfer(
            actor=self.owner, kind="seller_internal",
            from_warehouse=self.wh, to_warehouse=second, owner=self.store,
            lines=[{"variant": self.variant, "quantity": "5"}],
        )
        rows = self.seller_rows()
        for kind, warehouse in ((KIND.TRANSFER_OUT, self.wh),
                                (KIND.TRANSFER_IN, second)):
            movement = self.movement(kind, warehouse)
            self.assertEqual(rows[movement.pk]["actor_id"], self.owner.pk)

    def test_platform_serializer_still_shows_actor(self):
        self.run_flow(S2P)
        movement = self.movement(KIND.TRANSFER_IN, self.central)
        data = StockMovementSerializer(movement).data
        self.assertEqual(data["actor_id"], self.admin.pk)