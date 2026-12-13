"""Database rules of the purchase receipt model."""
from django.db import IntegrityError, transaction

from apps.invoices import rules
from apps.invoices.models import PurchaseReceipt
from apps.invoices.tests.issue_base import IssueBase


class PurchaseReceiptModelTests(IssueBase):
    def setUp(self):
        super().setUp()
        variant = self.make_item()
        self.invoice = self.issue(
            [self.line(variant)], kind=rules.KIND_PURCHASE
        )

    def receive(self):
        return PurchaseReceipt.objects.create(
            invoice=self.invoice, received_by=self.actor
        )

    def test_receipt_is_linked_to_the_invoice(self):
        receipt = self.receive()
        self.assertEqual(self.invoice.receipt, receipt)
        self.assertEqual(receipt.received_by, self.actor)
        self.assertIsNotNone(receipt.received_at)

    def test_second_receipt_of_the_same_invoice_is_rejected(self):
        self.receive()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.receive()
        self.assertEqual(PurchaseReceipt.objects.count(), 1)

    def test_receipt_cannot_be_updated(self):
        receipt = self.receive()
        with self.assertRaises(RuntimeError):
            receipt.save()
        with self.assertRaises(RuntimeError):
            PurchaseReceipt.objects.filter(pk=receipt.pk).update(
                received_by=self.actor
            )

    def test_receipt_cannot_be_deleted(self):
        receipt = self.receive()
        with self.assertRaises(RuntimeError):
            receipt.delete()
        with self.assertRaises(RuntimeError):
            PurchaseReceipt.objects.filter(pk=receipt.pk).delete()
        self.assertEqual(PurchaseReceipt.objects.count(), 1)