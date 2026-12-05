"""Services for workflow transfers: request, approve, reject, cancel."""
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement, StockTransfer
from apps.inventory.tests.stock.api_base import SellerStockTestBase
from apps.inventory.tests.stock.base import (
    make_stock_item, make_stock_variant, make_store_product,
)
from apps.inventory.tests.transfers.base import KIND, STATUS, make_transfer
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import rules, services

S2P = "seller_to_platform"
R2S = "return_to_seller"


class WorkflowBase(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.admin = make_user()
        self.central = make_warehouse(name="Central")

    def lines(self, quantity="5"):
        return [{"variant": self.variant, "quantity": quantity}]

    def request(self, **extra):
        args = {
            "actor": self.owner, "kind": S2P,
            "from_warehouse": self.wh, "to_warehouse": self.central,
            "owner": self.store, "lines": self.lines(),
        }
        args.update(extra)
        return services.request_transfer(**args)

    def request_return(self, **extra):
        args = {
            "actor": self.owner, "kind": R2S,
            "from_warehouse": self.central, "to_warehouse": self.wh,
            "owner": self.store, "lines": self.lines(),
        }
        args.update(extra)
        return services.request_transfer(**args)

    def approved(self):
        transfer = self.request()
        services.approve_transfer(actor=self.admin, transfer=transfer)
        return transfer

    def reload(self, transfer):
        return StockTransfer.objects.get(pk=transfer.pk)

    def actions(self):
        return list(
            AuditLog.objects.filter(action__startswith="transfer.")
            .order_by("id").values_list("action", flat=True)
        )

    def assert_nothing_written(self):
        self.assertFalse(StockTransfer.objects.exists())
        self.assertEqual(self.actions(), [])
        self.assertFalse(StockMovement.objects.exists())

    def assert_error(self, field, func, **kwargs):
        with self.assertRaises(ValidationError) as ctx:
            func(**kwargs)
        self.assertIn(field, ctx.exception.detail)


class RequestTests(WorkflowBase):
    def test_creates_requested_transfer(self):
        transfer = self.reload(self.request(note="لطفاً بررسی شود"))
        self.assertEqual(transfer.kind, S2P)
        self.assertEqual(transfer.status, STATUS.REQUESTED)
        self.assertEqual(transfer.owner_id, self.store.pk)
        self.assertEqual(transfer.from_warehouse_id, self.wh.pk)
        self.assertEqual(transfer.to_warehouse_id, self.central.pk)
        self.assertEqual(transfer.requested_by_id, self.owner.pk)
        self.assertEqual(transfer.note, "لطفاً بررسی شود")
        for name in ("approved_by", "rejected_by", "cancelled_by",
                     "shipped_by", "received_by"):
            self.assertIsNone(getattr(transfer, name), name)

    def test_lines_have_no_sent_or_received_yet(self):
        transfer = self.request()
        line = transfer.lines.get()
        self.assertEqual(line.variant_id, self.variant.pk)
        self.assertEqual(line.quantity_requested, Decimal("5"))
        self.assertIsNone(line.quantity_sent)
        self.assertIsNone(line.quantity_received)

    def test_moves_and_reserves_no_stock(self):
        make_stock_item(self.wh, self.variant, owner=self.store, quantity=10)
        self.request()
        self.assertFalse(StockMovement.objects.exists())
        item = StockItem.objects.get(warehouse=self.wh, variant=self.variant)
        self.assertEqual(item.quantity, Decimal("10"))
        self.assertFalse(StockItem.objects.filter(warehouse=self.central).exists())

    def test_request_does_not_need_source_stock(self):
        transfer = self.request()
        self.assertEqual(transfer.status, STATUS.REQUESTED)

    def test_logs_requested(self):
        transfer = self.request()
        self.assertEqual(self.actions(), ["transfer.requested"])
        log = AuditLog.objects.get(action="transfer.requested")
        self.assertEqual(log.target_type, "inventory.stocktransfer")
        self.assertEqual(str(log.target_id), str(transfer.pk))
        self.assertEqual(log.actor_id, self.owner.pk)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.metadata["kind"], S2P)
        self.assertEqual(log.metadata["from_warehouse_id"], self.wh.pk)
        self.assertEqual(log.metadata["to_warehouse_id"], self.central.pk)
        entry = log.metadata["lines"][0]
        self.assertEqual(entry["variant_id"], self.variant.pk)
        self.assertEqual(Decimal(entry["quantity_requested"]), Decimal("5"))

    def test_return_to_seller_request(self):
        transfer = self.reload(self.request_return())
        self.assertEqual(transfer.kind, R2S)
        self.assertEqual(transfer.status, STATUS.REQUESTED)
        self.assertEqual(transfer.from_warehouse_id, self.central.pk)
        self.assertEqual(transfer.to_warehouse_id, self.wh.pk)
        self.assertEqual(self.actions(), ["transfer.requested"])

    def test_instant_kind_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            self.request(kind="seller_internal")
        self.assert_nothing_written()

    def test_wrong_warehouses_rejected(self):
        other = make_warehouse(self.store, "Other")
        self.assert_error(
            "warehouse_id", self.request, to_warehouse=other,
        )
        self.assert_nothing_written()

    def test_unapproved_product_rejected_for_central(self):
        draft = make_stock_variant(status="draft")
        make_store_product(self.store, draft, self.owner)
        self.assert_error(
            "variant_id", self.request,
            lines=[{"variant": draft, "quantity": "5"}],
        )
        self.assert_nothing_written()

    def test_inactive_central_warehouse_rejected(self):
        off = make_warehouse(name="Off", is_active=False)
        self.assert_error("warehouse_id", self.request, to_warehouse=off)
        self.assert_nothing_written()

    def test_variant_not_in_store_rejected(self):
        stranger = make_stock_variant()
        self.assert_error(
            "variant_id", self.request,
            lines=[{"variant": stranger, "quantity": "5"}],
        )
        self.assert_nothing_written()

    def test_empty_lines_rejected(self):
        self.assert_error("lines", self.request, lines=[])
        self.assert_nothing_written()

    def test_duplicate_variant_rejected(self):
        self.assert_error(
            "lines", self.request,
            lines=self.lines() + self.lines("2"),
        )
        self.assert_nothing_written()

    def test_zero_quantity_rejected(self):
        self.assert_error("lines", self.request, lines=self.lines("0"))
        self.assert_nothing_written()

    def test_too_long_note_rejected(self):
        self.assert_error("note", self.request, note="x" * 201)
        self.assert_nothing_written()


class ApproveTests(WorkflowBase):
    def test_approve_sets_status_and_stamps(self):
        transfer = self.request()
        services.approve_transfer(actor=self.admin, transfer=transfer)
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.APPROVED)
        self.assertEqual(transfer.approved_by_id, self.admin.pk)
        self.assertIsNotNone(transfer.approved_at)
        self.assertIsNone(transfer.rejected_by)

    def test_approve_moves_no_stock(self):
        self.approved()
        self.assertFalse(StockMovement.objects.exists())

    def test_logs_approved(self):
        transfer = self.approved()
        self.assertEqual(self.actions(), ["transfer.requested", "transfer.approved"])
        log = AuditLog.objects.get(action="transfer.approved")
        self.assertEqual(log.actor_id, self.admin.pk)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(str(log.target_id), str(transfer.pk))

    def test_approve_twice_rejected(self):
        transfer = self.approved()
        self.assert_error(
            "status", services.approve_transfer,
            actor=self.admin, transfer=transfer,
        )
        self.assertEqual(self.actions(), ["transfer.requested", "transfer.approved"])

    def test_approve_instant_transfer_rejected(self):
        other = make_warehouse(self.store, "Second")
        instant = make_transfer(
            self.wh, other, self.owner, self.store,
            kind=KIND.SELLER_INTERNAL, status=STATUS.RECEIVED,
        )
        self.assert_error(
            "status", services.approve_transfer,
            actor=self.admin, transfer=instant,
        )
        self.assertEqual(self.actions(), [])

    def test_approve_return_to_seller(self):
        transfer = self.request_return()
        services.approve_transfer(actor=self.admin, transfer=transfer)
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)


class RejectTests(WorkflowBase):
    def test_reject_sets_status_reason_and_stamps(self):
        transfer = self.request()
        services.reject_transfer(
            actor=self.admin, transfer=transfer, reason="کالا مجاز نیست",
        )
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.REJECTED)
        self.assertEqual(transfer.rejection_reason, "کالا مجاز نیست")
        self.assertEqual(transfer.rejected_by_id, self.admin.pk)
        self.assertIsNotNone(transfer.rejected_at)
        self.assertIsNone(transfer.approved_by)

    def test_logs_rejected_with_reason(self):
        transfer = self.request()
        services.reject_transfer(
            actor=self.admin, transfer=transfer, reason="کالا مجاز نیست",
        )
        self.assertEqual(self.actions(), ["transfer.requested", "transfer.rejected"])
        log = AuditLog.objects.get(action="transfer.rejected")
        self.assertEqual(log.actor_id, self.admin.pk)
        self.assertEqual(log.metadata["reason"], "کالا مجاز نیست")

    def test_short_or_empty_reason_rejected_and_nothing_changes(self):
        transfer = self.request()
        for reason in ("", "abc", "abcd"):
            with self.subTest(reason=reason):
                self.assert_error(
                    "reason", services.reject_transfer,
                    actor=self.admin, transfer=transfer, reason=reason,
                )
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.REQUESTED)
        self.assertEqual(transfer.rejection_reason, "")
        self.assertIsNone(transfer.rejected_by)
        self.assertEqual(self.actions(), ["transfer.requested"])

    def test_reason_of_exactly_min_length_accepted(self):
        self.assertEqual(rules.MIN_REASON_LENGTH, 5)
        transfer = self.request()
        services.reject_transfer(
            actor=self.admin, transfer=transfer, reason="abcde",
        )
        self.assertEqual(self.reload(transfer).status, STATUS.REJECTED)

    def test_reject_after_approve_rejected(self):
        transfer = self.approved()
        self.assert_error(
            "status", services.reject_transfer,
            actor=self.admin, transfer=transfer, reason="دلیل کافی",
        )
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)

    def test_approve_after_reject_rejected(self):
        transfer = self.request()
        services.reject_transfer(
            actor=self.admin, transfer=transfer, reason="دلیل کافی",
        )
        self.assert_error(
            "status", services.approve_transfer,
            actor=self.admin, transfer=transfer,
        )
        self.assertEqual(self.reload(transfer).status, STATUS.REJECTED)


class CancelTests(WorkflowBase):
    def test_cancel_from_requested(self):
        transfer = self.request()
        services.cancel_transfer(actor=self.owner, transfer=transfer)
        transfer = self.reload(transfer)
        self.assertEqual(transfer.status, STATUS.CANCELLED)
        self.assertEqual(transfer.cancelled_by_id, self.owner.pk)
        self.assertIsNotNone(transfer.cancelled_at)

    def test_logs_cancelled(self):
        transfer = self.request()
        services.cancel_transfer(actor=self.owner, transfer=transfer)
        self.assertEqual(self.actions(), ["transfer.requested", "transfer.cancelled"])
        log = AuditLog.objects.get(action="transfer.cancelled")
        self.assertEqual(log.actor_id, self.owner.pk)
        self.assertEqual(log.store_id, self.store.pk)

    def test_cancel_moves_no_stock(self):
        transfer = self.request()
        services.cancel_transfer(actor=self.owner, transfer=transfer)
        self.assertFalse(StockMovement.objects.exists())

    def test_cancel_after_approve_rejected(self):
        transfer = self.approved()
        self.assert_error(
            "status", services.cancel_transfer,
            actor=self.owner, transfer=transfer,
        )
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)

    def test_cancel_twice_rejected(self):
        transfer = self.request()
        services.cancel_transfer(actor=self.owner, transfer=transfer)
        self.assert_error(
            "status", services.cancel_transfer,
            actor=self.owner, transfer=transfer,
        )
        self.assertEqual(self.actions(), ["transfer.requested", "transfer.cancelled"])

    def test_cancel_after_reject_rejected(self):
        transfer = self.request()
        services.reject_transfer(
            actor=self.admin, transfer=transfer, reason="دلیل کافی",
        )
        self.assert_error(
            "status", services.cancel_transfer,
            actor=self.owner, transfer=transfer,
        )

    def test_cancel_return_to_seller(self):
        transfer = self.request_return()
        services.cancel_transfer(actor=self.owner, transfer=transfer)
        self.assertEqual(self.reload(transfer).status, STATUS.CANCELLED)


class WrongSideTests(WorkflowBase):
    def setUp(self):
        super().setUp()
        make_stock_item(self.wh, self.variant, owner=self.store, quantity=10)
        make_stock_item(self.central, self.variant, owner=self.store, quantity=10)

    def approved_return(self):
        transfer = self.request_return()
        services.approve_transfer(actor=self.admin, transfer=transfer)
        return transfer

    def test_ship_by_wrong_side_rejected(self):
        cases = (
            ("seller_to_platform", self.approved, rules.PLATFORM),
            ("return_to_seller", self.approved_return, rules.SELLER),
        )
        for name, make, wrong_side in cases:
            with self.subTest(kind=name):
                transfer = make()
                self.assert_error(
                    "status", services.ship_transfer,
                    actor=self.admin, transfer=transfer, side=wrong_side,
                )
                self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)
                self.assertFalse(StockMovement.objects.exists())

    def test_receive_by_wrong_side_rejected(self):
        cases = (
            ("seller_to_platform", self.approved, rules.SELLER),
            ("return_to_seller", self.approved_return, rules.PLATFORM),
        )
        for name, make, wrong_side in cases:
            with self.subTest(kind=name):
                transfer = make()
                self.assert_error(
                    "status", services.receive_transfer,
                    actor=self.admin, transfer=transfer, side=wrong_side,
                )
                self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)
                self.assertFalse(StockMovement.objects.exists())

    def test_ship_before_approve_rejected(self):
        transfer = self.request()
        self.assert_error(
            "status", services.ship_transfer,
            actor=self.owner, transfer=transfer, side=rules.SELLER,
        )
        self.assertEqual(self.reload(transfer).status, STATUS.REQUESTED)
        self.assertFalse(StockMovement.objects.exists())
        self.assertEqual(self.actions(), ["transfer.requested"])