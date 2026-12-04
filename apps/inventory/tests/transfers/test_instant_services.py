"""Services for instant transfers (seller_internal and platform_internal)."""
from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store, make_user
from apps.core.models import AuditLog
from apps.inventory.models import (
    StockItem, StockMovement, StockTransfer, StockTransferLine,
)
from apps.inventory.tests.stock.api_base import SellerStockTestBase
from apps.inventory.tests.stock.base import (
    make_stock_item, make_stock_variant, make_store_product,
)
from apps.inventory.tests.transfers.base import KIND, STATUS
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services

SELLER_INTERNAL = "seller_internal"
PLATFORM_INTERNAL = "platform_internal"


def assert_nothing_written(case):
    """A rejected transfer leaves no transfer, line, movement or log."""
    case.assertFalse(StockTransfer.objects.exists())
    case.assertFalse(StockTransferLine.objects.exists())
    case.assertFalse(StockMovement.objects.exists())
    case.assertFalse(
        AuditLog.objects.filter(action__startswith="transfer.").exists()
    )
    case.assertFalse(
        AuditLog.objects.filter(action__startswith="stock.").exists()
    )


def movements_of(transfer):
    return list(
        StockMovement.objects.filter(
            reference_type=services.REFERENCE_TYPE,
            reference_id=str(transfer.pk),
        ).order_by("id")
    )


class SellerInstantTests(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.wh2 = make_warehouse(self.store, "Second")
        make_stock_item(self.wh, self.variant, owner=self.store, quantity=10)

    def lines(self, *pairs):
        return [{"variant": v, "quantity": q} for v, q in pairs]

    def transfer(self, quantity="4", **extra):
        args = {
            "actor": self.owner, "kind": SELLER_INTERNAL,
            "from_warehouse": self.wh, "to_warehouse": self.wh2,
            "owner": self.store,
            "lines": self.lines((self.variant, quantity)),
        }
        args.update(extra)
        return services.create_instant_transfer(**args)

    def quantity(self, warehouse, variant):
        return StockItem.objects.get(
            warehouse=warehouse, variant=variant, owner=self.store
        ).quantity

    def assert_rejected(self, field, **extra):
        with self.assertRaises(ValidationError) as ctx:
            self.transfer(**extra)
        self.assertIn(field, ctx.exception.detail)
        assert_nothing_written(self)

    def test_moves_stock_and_marks_received(self):
        transfer = self.transfer()
        transfer.refresh_from_db()
        self.assertEqual(transfer.kind, SELLER_INTERNAL)
        self.assertEqual(transfer.status, STATUS.RECEIVED)
        self.assertEqual(transfer.owner_id, self.store.pk)
        self.assertEqual(self.quantity(self.wh, self.variant), Decimal("6"))
        self.assertEqual(self.quantity(self.wh2, self.variant), Decimal("4"))

    def test_writes_out_then_in_movements(self):
        transfer = self.transfer()
        moves = movements_of(transfer)
        self.assertEqual(len(moves), 2)
        out, into = moves
        self.assertEqual(out.kind, "transfer_out")
        self.assertEqual(out.change, Decimal("-4"))
        self.assertEqual(out.quantity_after, Decimal("6"))
        self.assertEqual(out.stock_item.warehouse_id, self.wh.pk)
        self.assertEqual(out.actor_id, self.owner.pk)
        self.assertEqual(into.kind, "transfer_in")
        self.assertEqual(into.change, Decimal("4"))
        self.assertEqual(into.quantity_after, Decimal("4"))
        self.assertEqual(into.stock_item.warehouse_id, self.wh2.pk)
        self.assertEqual(into.actor_id, self.owner.pk)

    def test_line_records_the_quantity(self):
        transfer = self.transfer()
        line = transfer.lines.get()
        self.assertEqual(line.variant_id, self.variant.pk)
        self.assertEqual(line.quantity_requested, Decimal("4"))
        self.assertEqual(line.quantity_sent, Decimal("4"))
        self.assertEqual(line.quantity_received, Decimal("4"))

    def test_stamps_actor_and_times(self):
        transfer = self.transfer()
        transfer.refresh_from_db()
        self.assertEqual(transfer.requested_by_id, self.owner.pk)
        self.assertEqual(transfer.shipped_by_id, self.owner.pk)
        self.assertEqual(transfer.received_by_id, self.owner.pk)
        self.assertIsNotNone(transfer.shipped_at)
        self.assertIsNotNone(transfer.received_at)
        self.assertIsNone(transfer.approved_by)
        self.assertIsNone(transfer.rejected_by)
        self.assertIsNone(transfer.cancelled_by)

    def test_logs_completed_with_details(self):
        transfer = self.transfer()
        self.assertEqual(
            AuditLog.objects.filter(action__startswith="transfer.").count(), 1
        )
        log = AuditLog.objects.get(action="transfer.completed")
        self.assertEqual(log.target_type, "inventory.stocktransfer")
        self.assertEqual(str(log.target_id), str(transfer.pk))
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.metadata["transfer_id"], transfer.pk)
        self.assertEqual(log.metadata["kind"], SELLER_INTERNAL)
        self.assertEqual(log.metadata["from_warehouse_id"], self.wh.pk)
        self.assertEqual(log.metadata["to_warehouse_id"], self.wh2.pk)
        self.assertEqual(log.metadata["owner_store_id"], self.store.pk)
        entry = log.metadata["lines"][0]
        self.assertEqual(entry["variant_id"], self.variant.pk)
        self.assertEqual(Decimal(entry["quantity_requested"]), Decimal("4"))

    def test_logs_the_two_movements(self):
        self.transfer()
        self.assertEqual(
            AuditLog.objects.filter(action="stock.transfer_out").count(), 1
        )
        self.assertEqual(
            AuditLog.objects.filter(action="stock.transfer_in").count(), 1
        )

    def test_moves_several_lines(self):
        variant2 = make_stock_variant()
        make_store_product(self.store, variant2, self.owner)
        make_stock_item(self.wh, variant2, owner=self.store, quantity=5)
        transfer = self.transfer(
            lines=self.lines((self.variant, "4"), (variant2, "5"))
        )
        self.assertEqual(transfer.lines.count(), 2)
        self.assertEqual(len(movements_of(transfer)), 4)
        self.assertEqual(self.quantity(self.wh, self.variant), Decimal("6"))
        self.assertEqual(self.quantity(self.wh, variant2), Decimal("0"))
        self.assertEqual(self.quantity(self.wh2, self.variant), Decimal("4"))
        self.assertEqual(self.quantity(self.wh2, variant2), Decimal("5"))

    def test_adds_to_existing_target_stock(self):
        make_stock_item(self.wh2, self.variant, owner=self.store, quantity=2)
        transfer = self.transfer(quantity="3")
        out, into = movements_of(transfer)
        self.assertEqual(out.quantity_after, Decimal("7"))
        self.assertEqual(into.quantity_after, Decimal("5"))
        self.assertEqual(self.quantity(self.wh, self.variant), Decimal("7"))
        self.assertEqual(self.quantity(self.wh2, self.variant), Decimal("5"))

    def test_insufficient_stock_rolls_back(self):
        self.assert_rejected("change", quantity="11")
        self.assertEqual(self.quantity(self.wh, self.variant), Decimal("10"))
        self.assertFalse(StockItem.objects.filter(warehouse=self.wh2).exists())

    def test_second_line_short_rolls_back_first_line(self):
        variant2 = make_stock_variant()
        make_store_product(self.store, variant2, self.owner)
        make_stock_item(self.wh, variant2, owner=self.store, quantity=1)
        self.assert_rejected(
            "change", lines=self.lines((self.variant, "4"), (variant2, "4")),
        )
        self.assertEqual(self.quantity(self.wh, self.variant), Decimal("10"))
        self.assertEqual(self.quantity(self.wh, variant2), Decimal("1"))
        self.assertFalse(StockItem.objects.filter(warehouse=self.wh2).exists())

    def test_inactive_target_rolls_back(self):
        off = make_warehouse(self.store, "Off", is_active=False)
        self.assert_rejected("warehouse_id", to_warehouse=off)
        self.assertEqual(self.quantity(self.wh, self.variant), Decimal("10"))

    def test_workflow_kind_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            self.transfer(kind=KIND.SELLER_TO_PLATFORM)
        assert_nothing_written(self)

    def test_other_store_warehouse_rejected(self):
        _other_owner, other_store = make_store()
        theirs = make_warehouse(other_store, "Theirs")
        self.assert_rejected("warehouse_id", to_warehouse=theirs)

    def test_other_owner_rejected(self):
        _other_owner, other_store = make_store()
        self.assert_rejected("warehouse_id", owner=other_store)

    def test_missing_owner_rejected(self):
        self.assert_rejected("warehouse_id", owner=None)

    def test_same_warehouse_rejected(self):
        self.assert_rejected("warehouse_id", to_warehouse=self.wh)


class PlatformInstantTests(TestCase):
    def setUp(self):
        self.admin = make_user()
        self.central_a = make_warehouse(name="CentralA")
        self.central_b = make_warehouse(name="CentralB")
        self.variant = make_stock_variant()
        make_stock_item(self.central_a, self.variant, owner=None, quantity=10)

    def transfer(self, **extra):
        args = {
            "actor": self.admin, "kind": PLATFORM_INTERNAL,
            "from_warehouse": self.central_a, "to_warehouse": self.central_b,
            "owner": None,
            "lines": [{"variant": self.variant, "quantity": "4"}],
        }
        args.update(extra)
        return services.create_instant_transfer(**args)

    def quantity(self, warehouse):
        return StockItem.objects.get(
            warehouse=warehouse, variant=self.variant, owner=None
        ).quantity

    def test_moves_between_central_warehouses(self):
        transfer = self.transfer()
        transfer.refresh_from_db()
        self.assertEqual(transfer.status, STATUS.RECEIVED)
        self.assertIsNone(transfer.owner)
        self.assertEqual(self.quantity(self.central_a), Decimal("6"))
        self.assertEqual(self.quantity(self.central_b), Decimal("4"))
        out, into = movements_of(transfer)
        self.assertEqual(out.kind, "transfer_out")
        self.assertEqual(out.change, Decimal("-4"))
        self.assertEqual(into.kind, "transfer_in")
        self.assertEqual(into.change, Decimal("4"))
        self.assertEqual(out.actor_id, self.admin.pk)

    def test_logs_without_store(self):
        transfer = self.transfer()
        log = AuditLog.objects.get(action="transfer.completed")
        self.assertIsNone(log.store_id)
        self.assertEqual(str(log.target_id), str(transfer.pk))
        self.assertEqual(log.metadata["kind"], PLATFORM_INTERNAL)
        self.assertIsNone(log.metadata["owner_store_id"])

    def test_seller_warehouse_rejected(self):
        _owner, store = make_store()
        theirs = make_warehouse(store, "Theirs")
        with self.assertRaises(ValidationError) as ctx:
            self.transfer(to_warehouse=theirs)
        self.assertIn("warehouse_id", ctx.exception.detail)
        assert_nothing_written(self)
        self.assertEqual(self.quantity(self.central_a), Decimal("10"))

    def test_owner_on_platform_transfer_rejected(self):
        owner, store = make_store()
        make_store_product(store, self.variant, owner)
        make_stock_item(self.central_a, self.variant, owner=store, quantity=10)
        with self.assertRaises(ValidationError) as ctx:
            self.transfer(owner=store)
        self.assertIn("warehouse_id", ctx.exception.detail)
        assert_nothing_written(self)