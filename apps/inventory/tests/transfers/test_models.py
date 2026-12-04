from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.inventory.models import StockTransfer, StockTransferLine
from apps.inventory.tests.stock.base import make_stock_variant
from apps.inventory.tests.warehouses.base import make_warehouse

KIND = StockTransfer.Kind
STATUS = StockTransfer.Status


class TransferBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.user = make_user()
        self.seller_wh = make_warehouse(self.store, "S1")
        self.seller_wh2 = make_warehouse(self.store, "S2")
        self.central = make_warehouse(None, "C1")
        self.central2 = make_warehouse(None, "C2")
        self.variant = make_stock_variant()

    def make_transfer(self, **extra):
        values = {
            "kind": KIND.SELLER_TO_PLATFORM,
            "from_warehouse": self.seller_wh,
            "to_warehouse": self.central,
            "owner": self.store,
            "requested_by": self.user,
        }
        values.update(extra)
        return StockTransfer.objects.create(**values)

    def make_line(self, transfer=None, **extra):
        values = {
            "transfer": transfer or self.make_transfer(),
            "variant": self.variant,
            "quantity_requested": Decimal("50"),
        }
        values.update(extra)
        return StockTransferLine.objects.create(**values)

    def assert_db_rejects(self, func, *args, **kwargs):
        with self.assertRaises(IntegrityError), transaction.atomic():
            func(*args, **kwargs)


class StockTransferTests(TransferBase):
    def test_defaults(self):
        transfer = self.make_transfer()
        self.assertEqual(transfer.status, STATUS.REQUESTED)
        self.assertEqual(transfer.note, "")
        self.assertIsNone(transfer.approved_by)
        self.assertIsNotNone(transfer.created_at)

    def test_same_warehouse_rejected(self):
        self.assert_db_rejects(self.make_transfer, to_warehouse=self.seller_wh)

    def test_owner_required_for_workflow_kind(self):
        self.assert_db_rejects(self.make_transfer, owner=None)

    def test_owner_optional_for_platform_internal(self):
        transfer = self.make_transfer(
            kind=KIND.PLATFORM_INTERNAL, from_warehouse=self.central,
            to_warehouse=self.central2, owner=None, status=STATUS.RECEIVED,
        )
        self.assertIsNone(transfer.owner)

    def test_instant_kind_must_be_received(self):
        self.assert_db_rejects(
            self.make_transfer, kind=KIND.SELLER_INTERNAL,
            from_warehouse=self.seller_wh, to_warehouse=self.seller_wh2,
        )
        transfer = self.make_transfer(
            kind=KIND.SELLER_INTERNAL, from_warehouse=self.seller_wh,
            to_warehouse=self.seller_wh2, status=STATUS.RECEIVED,
        )
        self.assertEqual(transfer.status, STATUS.RECEIVED)

    def test_rejected_needs_reason(self):
        self.assert_db_rejects(self.make_transfer, status=STATUS.REJECTED)
        transfer = self.make_transfer(
            status=STATUS.REJECTED, rejection_reason="not needed"
        )
        self.assertEqual(transfer.status, STATUS.REJECTED)

    def test_newest_first(self):
        first = self.make_transfer()
        second = self.make_transfer()
        self.assertEqual(
            list(StockTransfer.objects.all()), [second, first]
        )


class StockTransferLineTests(TransferBase):
    def test_basic_line(self):
        line = self.make_line()
        self.assertIsNone(line.quantity_sent)
        self.assertIsNone(line.quantity_received)
        self.assertIsNone(line.discrepancy)

    def test_variant_unique_in_one_transfer(self):
        transfer = self.make_transfer()
        self.make_line(transfer)
        self.assert_db_rejects(self.make_line, transfer)

    def test_requested_must_be_positive(self):
        self.assert_db_rejects(self.make_line, quantity_requested=Decimal("0"))

    def test_sent_must_be_positive_and_not_above_requested(self):
        self.assert_db_rejects(self.make_line, quantity_sent=Decimal("0"))
        self.assert_db_rejects(self.make_line, quantity_sent=Decimal("51"))
        line = self.make_line(quantity_sent=Decimal("50"))
        self.assertEqual(line.quantity_sent, Decimal("50"))

    def test_received_needs_sent(self):
        self.assert_db_rejects(self.make_line, quantity_received=Decimal("1"))

    def test_received_not_above_sent(self):
        self.assert_db_rejects(
            self.make_line, quantity_sent=Decimal("50"),
            quantity_received=Decimal("52"),
        )

    def test_received_may_be_zero(self):
        line = self.make_line(
            quantity_sent=Decimal("50"), quantity_received=Decimal("0")
        )
        self.assertEqual(line.discrepancy, Decimal("50"))

    def test_discrepancy_is_sent_minus_received(self):
        line = self.make_line(
            quantity_sent=Decimal("50"), quantity_received=Decimal("48")
        )
        self.assertEqual(line.discrepancy, Decimal("2"))

    def test_no_discrepancy_when_equal(self):
        line = self.make_line(
            quantity_sent=Decimal("50"), quantity_received=Decimal("50")
        )
        self.assertEqual(line.discrepancy, Decimal("0"))