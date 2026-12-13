"""Tests of receive_purchase: one-shot receipt of a purchase invoice."""
from decimal import Decimal

from rest_framework.exceptions import ValidationError

from apps.catalog.models import ProductVariant
from apps.core.models import AuditLog
from apps.inventory.models import StockItem, StockMovement
from apps.invoices import rules, services
from apps.invoices.models import Invoice, PurchaseReceipt
from apps.invoices.tests.issue_base import IssueBase


class ReceivePurchaseTests(IssueBase):
    def setUp(self):
        super().setUp()
        self.v1 = self.make_item(name="Rice")
        self.v2 = self.make_item(name="Tea")

    def purchase(self, *pairs):
        lines = [self.line(v, quantity=q) for v, q in pairs]
        return self.issue(lines, kind=rules.KIND_PURCHASE)

    def receive(self, invoice):
        return services.receive_purchase(
            actor=self.actor, invoice=invoice
        )

    def stock_of(self, variant):
        item = StockItem.objects.filter(
            warehouse=self.warehouse, variant=variant, owner=self.store
        ).first()
        return item.quantity if item else None

    def test_every_line_goes_into_stock(self):
        invoice = self.purchase((self.v1, 3), (self.v2, 5))
        self.receive(invoice)
        self.assertEqual(self.stock_of(self.v1), Decimal("3"))
        self.assertEqual(self.stock_of(self.v2), Decimal("5"))

    def test_movement_points_to_the_invoice(self):
        invoice = self.purchase((self.v1, 3))
        self.receive(invoice)
        move = StockMovement.objects.get(stock_item__variant=self.v1)
        self.assertEqual(move.kind, "purchase_in")
        self.assertEqual(move.change, Decimal("3"))
        self.assertEqual(move.quantity_after, Decimal("3"))
        self.assertEqual(move.reference_type, "invoices.invoice")
        self.assertEqual(move.reference_id, str(invoice.pk))
        self.assertEqual(move.actor, self.actor)

    def test_stock_adds_up_over_two_invoices(self):
        self.receive(self.purchase((self.v1, 3)))
        self.receive(self.purchase((self.v1, 2)))
        self.assertEqual(self.stock_of(self.v1), Decimal("5"))

    def test_receipt_is_saved(self):
        invoice = self.purchase((self.v1, 1))
        receipt = self.receive(invoice)
        self.assertEqual(receipt.invoice_id, invoice.pk)
        self.assertEqual(receipt.received_by, self.actor)
        self.assertEqual(PurchaseReceipt.objects.count(), 1)

    def test_second_receipt_is_rejected(self):
        invoice = self.purchase((self.v1, 3))
        self.receive(invoice)
        with self.assertRaises(ValidationError) as ctx:
            self.receive(invoice)
        self.assertIn("invoice", ctx.exception.detail)
        self.assertEqual(self.stock_of(self.v1), Decimal("3"))
        self.assertEqual(PurchaseReceipt.objects.count(), 1)

    def test_one_bad_line_cancels_the_whole_receipt(self):
        invoice = self.purchase((self.v1, 3), (self.v2, 5))
        ProductVariant.objects.filter(pk=self.v2.pk).update(is_active=False)
        with self.assertRaises(ValidationError) as ctx:
            self.receive(invoice)
        self.assertIn("lines", ctx.exception.detail)
        self.assertIsNone(self.stock_of(self.v1))
        self.assertEqual(StockMovement.objects.count(), 0)
        self.assertEqual(PurchaseReceipt.objects.count(), 0)

    def test_only_a_purchase_invoice_can_be_received(self):
        invoice = self.issue([self.line(self.v1)], kind=rules.KIND_SALE)
        with self.assertRaises(ValidationError) as ctx:
            self.receive(invoice)
        self.assertIn("invoice", ctx.exception.detail)
        self.assertIsNone(self.stock_of(self.v1))

    def test_void_invoice_is_rejected(self):
        invoice = self.purchase((self.v1, 1))
        Invoice.objects.filter(pk=invoice.pk).update(status=rules.STATUS_VOID)
        with self.assertRaises(ValidationError) as ctx:
            self.receive(invoice)
        self.assertIn("invoice", ctx.exception.detail)
        self.assertIsNone(self.stock_of(self.v1))

    def test_actor_is_required(self):
        invoice = self.purchase((self.v1, 1))
        with self.assertRaises(ValueError):
            services.receive_purchase(actor=None, invoice=invoice)

    def test_receipt_is_logged(self):
        invoice = self.purchase((self.v1, 3), (self.v2, 5))
        receipt = self.receive(invoice)
        log = AuditLog.objects.get(action=services.PURCHASE_RECEIVED)
        self.assertEqual(log.actor, self.actor)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, "invoices.purchasereceipt")
        self.assertEqual(log.target_id, str(receipt.pk))
        self.assertEqual(
            log.metadata, {"invoice": invoice.pk, "line_count": 2}
        )
        moves = AuditLog.objects.filter(action="stock.purchase_in")
        self.assertEqual(moves.count(), 2)

    def test_failed_receipt_is_not_logged(self):
        invoice = self.purchase((self.v1, 3), (self.v2, 5))
        ProductVariant.objects.filter(pk=self.v2.pk).update(is_active=False)
        with self.assertRaises(ValidationError):
            self.receive(invoice)
        logs = AuditLog.objects.filter(
            action__in=[services.PURCHASE_RECEIVED, "stock.purchase_in"]
        )
        self.assertEqual(logs.count(), 0)