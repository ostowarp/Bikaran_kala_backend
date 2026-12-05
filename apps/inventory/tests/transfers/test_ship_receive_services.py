"""Services for ship and receive of workflow transfers."""
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement, StockTransfer, Warehouse
from apps.inventory.tests.stock.api_base import SellerStockTestBase
from apps.inventory.tests.stock.base import (
    make_stock_item, make_stock_variant, make_store_product,
)
from apps.inventory.tests.transfers.base import STATUS
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import rules, services

S2P = "seller_to_platform"
R2S = "return_to_seller"


class FlowBase(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.admin = make_user()
        self.central = make_warehouse(name="Central")

    def stock(self, warehouse, quantity, variant=None):
        return make_stock_item(
            warehouse, variant or self.variant,
            owner=self.store, quantity=quantity,
        )

    def extra_variant(self):
        variant = make_stock_variant()
        make_store_product(self.store, variant, self.owner)
        return variant

    def approved(self, kind=S2P, lines=None):
        if kind == S2P:
            source, target = self.wh, self.central
        else:
            source, target = self.central, self.wh
        transfer = services.request_transfer(
            actor=self.owner, kind=kind,
            from_warehouse=source, to_warehouse=target, owner=self.store,
            lines=lines or [{"variant": self.variant, "quantity": "5"}],
        )
        services.approve_transfer(actor=self.admin, transfer=transfer)
        return transfer

    def ship(self, transfer):
        if transfer.kind == S2P:
            actor, side = self.owner, rules.SELLER
        else:
            actor, side = self.admin, rules.PLATFORM
        return services.ship_transfer(
            actor=actor, transfer=transfer, side=side,
        )

    def receive(self, transfer, **extra):
        if transfer.kind == S2P:
            actor, side = self.admin, rules.PLATFORM
        else:
            actor, side = self.owner, rules.SELLER
        return services.receive_transfer(
            actor=actor, transfer=transfer, side=side, **extra,
        )

    def shipped(self, kind=S2P, lines=None):
        transfer = self.approved(kind, lines)
        self.ship(transfer)
        return transfer

    def reload(self, transfer):
        return StockTransfer.objects.get(pk=transfer.pk)

    def qty(self, warehouse, variant=None):
        return StockItem.objects.get(
            warehouse=warehouse, variant=variant or self.variant,
            owner=self.store,
        ).quantity

    def has_item(self, warehouse):
        return StockItem.objects.filter(warehouse=warehouse).exists()

    def moves(self, kind=None):
        found = StockMovement.objects.order_by("id")
        if kind:
            found = found.filter(kind=kind)
        return list(found)

    def actions(self):
        return list(
            AuditLog.objects.filter(action__startswith="transfer.")
            .order_by("id").values_list("action", flat=True)
        )

    def assert_error(self, field, func, **kwargs):
        with self.assertRaises(ValidationError) as ctx:
            func(**kwargs)
        self.assertIn(field, ctx.exception.detail)


class ShipTests(FlowBase):
    def setUp(self):
        super().setUp()
        self.stock(self.wh, 10)

    def test_takes_stock_out_and_marks_shipped(self):
        transfer = self.approved()
        self.ship(transfer)
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.SHIPPED)
        self.assertEqual(self.qty(self.wh), Decimal("5"))
        self.assertFalse(self.has_item(self.central))

    def test_sets_line_sent_and_stamps(self):
        transfer = self.approved()
        self.ship(transfer)
        transfer = self.reload(transfer)
        line = transfer.lines.get()
        self.assertEqual(line.quantity_requested, Decimal("5"))
        self.assertEqual(line.quantity_sent, Decimal("5"))
        self.assertIsNone(line.quantity_received)
        self.assertEqual(transfer.shipped_by_id, self.owner.pk)
        self.assertIsNotNone(transfer.shipped_at)
        self.assertIsNone(transfer.received_by)

    def test_writes_one_out_movement(self):
        transfer = self.approved()
        self.ship(transfer)
        moves = self.moves()
        self.assertEqual(len(moves), 1)
        move = moves[0]
        self.assertEqual(move.kind, "transfer_out")
        self.assertEqual(move.change, Decimal("-5"))
        self.assertEqual(move.quantity_after, Decimal("5"))
        self.assertEqual(move.stock_item.warehouse_id, self.wh.pk)
        self.assertEqual(move.actor_id, self.owner.pk)
        self.assertEqual(move.reference_type, services.REFERENCE_TYPE)
        self.assertEqual(move.reference_id, str(transfer.pk))

    def test_logs_shipped(self):
        transfer = self.approved()
        self.ship(transfer)
        self.assertEqual(
            self.actions(),
            ["transfer.requested", "transfer.approved", "transfer.shipped"],
        )
        log = AuditLog.objects.get(action="transfer.shipped")
        self.assertEqual(log.actor_id, self.owner.pk)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(str(log.target_id), str(transfer.pk))
        entry = log.metadata["lines"][0]
        self.assertEqual(entry["variant_id"], self.variant.pk)
        self.assertEqual(Decimal(entry["quantity_sent"]), Decimal("5"))

    def test_shipping_all_stock_leaves_a_zero_row(self):
        transfer = self.approved(
            lines=[{"variant": self.variant, "quantity": "10"}],
        )
        self.ship(transfer)
        self.assertEqual(self.qty(self.wh), Decimal("0"))
        self.assertEqual(self.reload(transfer).status, STATUS.SHIPPED)

    def test_short_stock_rejected(self):
        transfer = self.approved(
            lines=[{"variant": self.variant, "quantity": "11"}],
        )
        self.assert_error("change", self.ship, transfer=transfer)
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)
        self.assertEqual(self.qty(self.wh), Decimal("10"))
        self.assertEqual(self.moves(), [])
        self.assertIsNone(transfer.lines.get().quantity_sent)
        self.assertNotIn("transfer.shipped", self.actions())

    def test_missing_stock_row_rejected(self):
        other = self.extra_variant()
        transfer = self.approved(
            lines=[{"variant": other, "quantity": "1"}],
        )
        self.assert_error("change", self.ship, transfer=transfer)
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)
        self.assertEqual(self.moves(), [])

    def test_second_line_short_rolls_back(self):
        other = self.extra_variant()
        self.stock(self.wh, 1, other)
        transfer = self.approved(lines=[
            {"variant": self.variant, "quantity": "5"},
            {"variant": other, "quantity": "4"},
        ])
        self.assert_error("change", self.ship, transfer=transfer)
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)
        self.assertEqual(self.qty(self.wh), Decimal("10"))
        self.assertEqual(self.qty(self.wh, other), Decimal("1"))
        self.assertEqual(self.moves(), [])
        for line in transfer.lines.all():
            self.assertIsNone(line.quantity_sent)
        self.assertNotIn("transfer.shipped", self.actions())

    def test_ship_twice_rejected(self):
        transfer = self.shipped()
        self.assert_error("status", self.ship, transfer=transfer)
        self.assertEqual(self.qty(self.wh), Decimal("5"))
        self.assertEqual(len(self.moves()), 1)

    def test_return_to_seller_ships_from_central(self):
        self.stock(self.central, 10)
        transfer = self.approved(R2S)
        self.ship(transfer)
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.SHIPPED)
        self.assertEqual(transfer.shipped_by_id, self.admin.pk)
        self.assertEqual(self.qty(self.central), Decimal("5"))
        self.assertEqual(self.qty(self.wh), Decimal("10"))
        self.assertEqual(self.moves()[0].kind, "transfer_out")


class ReceiveTests(FlowBase):
    def setUp(self):
        super().setUp()
        self.stock(self.wh, 10)

    def assert_still_shipped(self, transfer):
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.SHIPPED)
        self.assertIsNone(transfer.received_by)
        self.assertEqual(self.moves("transfer_in"), [])
        for line in transfer.lines.all():
            self.assertIsNone(line.quantity_received)
        self.assertNotIn("transfer.received", self.actions())

    def test_full_receive_with_none(self):
        transfer = self.shipped()
        self.receive(transfer)
        transfer = self.reload(transfer)
        line = transfer.lines.get()
        self.assertEqual(transfer.status, STATUS.RECEIVED)
        self.assertEqual(line.quantity_received, Decimal("5"))
        self.assertEqual(line.discrepancy, Decimal("0"))
        self.assertEqual(transfer.discrepancy_note, "")
        self.assertEqual(self.qty(self.central), Decimal("5"))
        self.assertEqual(self.qty(self.wh), Decimal("5"))

    def test_writes_in_movement(self):
        transfer = self.shipped()
        self.receive(transfer)
        moves = self.moves()
        self.assertEqual([m.kind for m in moves],
                         ["transfer_out", "transfer_in"])
        move = moves[1]
        self.assertEqual(move.change, Decimal("5"))
        self.assertEqual(move.quantity_after, Decimal("5"))
        self.assertEqual(move.stock_item.warehouse_id, self.central.pk)
        self.assertEqual(move.actor_id, self.admin.pk)
        self.assertEqual(move.reference_type, services.REFERENCE_TYPE)
        self.assertEqual(move.reference_id, str(transfer.pk))

    def test_adds_to_existing_target_stock(self):
        self.stock(self.central, 2)
        transfer = self.shipped()
        self.receive(transfer)
        self.assertEqual(self.qty(self.central), Decimal("7"))
        self.assertEqual(self.moves("transfer_in")[0].quantity_after,
                         Decimal("7"))

    def test_stamps_and_logs_received(self):
        transfer = self.shipped()
        self.receive(transfer)
        transfer = self.reload(transfer)
        self.assertEqual(transfer.received_by_id, self.admin.pk)
        self.assertIsNotNone(transfer.received_at)
        self.assertEqual(transfer.shipped_by_id, self.owner.pk)
        log = AuditLog.objects.get(action="transfer.received")
        self.assertEqual(log.actor_id, self.admin.pk)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(str(log.target_id), str(transfer.pk))
        self.assertIs(log.metadata["has_discrepancy"], False)
        entry = log.metadata["lines"][0]
        self.assertEqual(entry["variant_id"], self.variant.pk)
        self.assertEqual(Decimal(entry["quantity_sent"]), Decimal("5"))
        self.assertEqual(Decimal(entry["quantity_received"]), Decimal("5"))

    def test_explicit_equal_quantity_needs_no_note(self):
        transfer = self.shipped()
        self.receive(transfer, received={self.variant.pk: "5"})
        self.assertEqual(self.reload(transfer).status, STATUS.RECEIVED)
        self.assertEqual(self.qty(self.central), Decimal("5"))

    def test_partial_receive_with_note(self):
        transfer = self.shipped()
        self.receive(
            transfer, received={self.variant.pk: "3"},
            discrepancy_note="دو عدد در راه گم شد",
        )
        transfer = self.reload(transfer)
        line = transfer.lines.get()
        self.assertEqual(transfer.status, STATUS.RECEIVED)
        self.assertEqual(transfer.discrepancy_note, "دو عدد در راه گم شد")
        self.assertEqual(line.quantity_sent, Decimal("5"))
        self.assertEqual(line.quantity_received, Decimal("3"))
        self.assertEqual(line.discrepancy, Decimal("2"))
        self.assertEqual(self.qty(self.central), Decimal("3"))
        moves = self.moves("transfer_in")
        self.assertEqual(len(moves), 1)
        self.assertEqual(moves[0].change, Decimal("3"))

    def test_partial_receive_logs_discrepancy(self):
        transfer = self.shipped()
        self.receive(
            transfer, received={self.variant.pk: "3"},
            discrepancy_note="دو عدد در راه گم شد",
        )
        log = AuditLog.objects.get(action="transfer.received")
        self.assertIs(log.metadata["has_discrepancy"], True)
        entry = log.metadata["lines"][0]
        self.assertEqual(Decimal(entry["quantity_received"]), Decimal("3"))

    def test_partial_receive_needs_a_real_note(self):
        transfer = self.shipped()
        for note in ("", "abcd"):
            with self.subTest(note=note):
                self.assert_error(
                    "discrepancy_note", self.receive, transfer=transfer,
                    received={self.variant.pk: "3"}, discrepancy_note=note,
                )
        self.assert_still_shipped(transfer)
        self.assertFalse(self.has_item(self.central))

    def test_over_received_rejected(self):
        transfer = self.shipped()
        self.assert_error(
            "lines", self.receive, transfer=transfer,
            received={self.variant.pk: "6"},
            discrepancy_note="بیشتر رسید",
        )
        self.assert_still_shipped(transfer)
        self.assertFalse(self.has_item(self.central))

    def test_negative_quantity_rejected(self):
        transfer = self.shipped()
        self.assert_error(
            "lines", self.receive, transfer=transfer,
            received={self.variant.pk: "-1"},
            discrepancy_note="منفی نوشته شد",
        )
        self.assert_still_shipped(transfer)

    def test_empty_received_dict_rejected(self):
        transfer = self.shipped()
        self.assert_error("lines", self.receive, transfer=transfer,
                          received={})
        self.assert_still_shipped(transfer)

    def test_missing_second_line_rejected(self):
        other = self.extra_variant()
        self.stock(self.wh, 4, other)
        transfer = self.shipped(lines=[
            {"variant": self.variant, "quantity": "5"},
            {"variant": other, "quantity": "4"},
        ])
        self.assert_error(
            "lines", self.receive, transfer=transfer,
            received={self.variant.pk: "5"},
        )
        self.assert_still_shipped(transfer)

    def test_two_lines_with_one_partial(self):
        other = self.extra_variant()
        self.stock(self.wh, 4, other)
        transfer = self.shipped(lines=[
            {"variant": self.variant, "quantity": "5"},
            {"variant": other, "quantity": "4"},
        ])
        self.receive(
            transfer, received={self.variant.pk: "5", other.pk: "2"},
            discrepancy_note="دو عدد از کالای دوم کم بود",
        )
        transfer = self.reload(transfer)
        first = transfer.lines.get(variant=self.variant)
        second = transfer.lines.get(variant=other)
        self.assertEqual(first.discrepancy, Decimal("0"))
        self.assertEqual(second.discrepancy, Decimal("2"))
        self.assertEqual(self.qty(self.central), Decimal("5"))
        self.assertEqual(self.qty(self.central, other), Decimal("2"))
        self.assertEqual(len(self.moves("transfer_in")), 2)
        self.assertEqual(transfer.status, STATUS.RECEIVED)

    def test_zero_receive_writes_no_movement(self):
        transfer = self.shipped()
        self.receive(
            transfer, received={self.variant.pk: "0"},
            discrepancy_note="کالا پیدا نشد",
        )
        transfer = self.reload(transfer)
        line = transfer.lines.get()
        self.assertEqual(transfer.status, STATUS.RECEIVED)
        self.assertEqual(line.quantity_received, Decimal("0"))
        self.assertEqual(line.discrepancy, Decimal("5"))
        self.assertEqual(self.moves("transfer_in"), [])
        self.assertEqual(len(self.moves()), 1)
        self.assertFalse(self.has_item(self.central))
        log = AuditLog.objects.get(action="transfer.received")
        self.assertIs(log.metadata["has_discrepancy"], True)

    def test_zero_receive_needs_a_note(self):
        transfer = self.shipped()
        self.assert_error(
            "discrepancy_note", self.receive, transfer=transfer,
            received={self.variant.pk: "0"},
        )
        self.assert_still_shipped(transfer)

    def test_receive_twice_rejected(self):
        transfer = self.shipped()
        self.receive(transfer)
        self.assert_error("status", self.receive, transfer=transfer)
        self.assertEqual(self.qty(self.central), Decimal("5"))
        self.assertEqual(len(self.moves("transfer_in")), 1)

    def test_receive_before_ship_rejected(self):
        transfer = self.approved()
        self.assert_error("status", self.receive, transfer=transfer)
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)
        self.assertEqual(self.moves(), [])

    def test_inactive_target_rejected_and_stays_shipped(self):
        transfer = self.shipped()
        Warehouse.objects.filter(pk=self.central.pk).update(is_active=False)
        self.assert_error("warehouse_id", self.receive, transfer=transfer)
        self.assert_still_shipped(transfer)
        self.assertFalse(self.has_item(self.central))
        self.assertEqual(self.qty(self.wh), Decimal("5"))

    def test_receive_works_after_target_is_active_again(self):
        transfer = self.shipped()
        Warehouse.objects.filter(pk=self.central.pk).update(is_active=False)
        self.assert_error("warehouse_id", self.receive, transfer=transfer)
        Warehouse.objects.filter(pk=self.central.pk).update(is_active=True)
        self.receive(transfer)
        self.assertEqual(self.reload(transfer).status, STATUS.RECEIVED)
        self.assertEqual(self.qty(self.central), Decimal("5"))

    def test_full_flow_logs_in_order(self):
        transfer = self.shipped()
        self.receive(transfer)
        self.assertEqual(self.actions(), [
            "transfer.requested", "transfer.approved",
            "transfer.shipped", "transfer.received",
        ])


class ReturnToSellerFlowTests(FlowBase):
    def setUp(self):
        super().setUp()
        self.stock(self.central, 10)

    def test_full_flow(self):
        transfer = self.shipped(R2S)
        self.receive(transfer)
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.RECEIVED)
        self.assertEqual(transfer.shipped_by_id, self.admin.pk)
        self.assertEqual(transfer.received_by_id, self.owner.pk)
        self.assertEqual(self.qty(self.central), Decimal("5"))
        self.assertEqual(self.qty(self.wh), Decimal("5"))
        self.assertEqual([m.kind for m in self.moves()],
                         ["transfer_out", "transfer_in"])
        self.assertEqual(self.actions(), [
            "transfer.requested", "transfer.approved",
            "transfer.shipped", "transfer.received",
        ])

    def test_partial_receive_by_seller(self):
        transfer = self.shipped(R2S)
        self.receive(
            transfer, received={self.variant.pk: "2"},
            discrepancy_note="سه عدد آسیب دیده بود",
        )
        line = self.reload(transfer).lines.get()
        self.assertEqual(line.discrepancy, Decimal("3"))
        self.assertEqual(self.qty(self.wh), Decimal("2"))
        self.assertEqual(self.qty(self.central), Decimal("5"))


class ZeroReceiveToInactiveTargetTests(FlowBase):
    def setUp(self):
        super().setUp()
        self.stock(self.wh, 10)

    def test_zero_receive_to_inactive_target_rejected(self):
        transfer = self.shipped()
        Warehouse.objects.filter(pk=self.central.pk).update(is_active=False)
        self.assert_error(
            "warehouse_id", self.receive, transfer=transfer,
            received={self.variant.pk: "0"},
            discrepancy_note="کالا پیدا نشد",
        )
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.SHIPPED)
        self.assertIsNone(transfer.lines.get().quantity_received)
        self.assertNotIn("transfer.received", self.actions())