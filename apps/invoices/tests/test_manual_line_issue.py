"""Tests of issue_invoice with lines that have no variant (services)."""
from rest_framework.exceptions import ValidationError

from apps.invoices import rules, services
from apps.invoices.models import Invoice, InvoiceCounter
from apps.invoices.tests.test_services_header import HeaderBase
from apps.invoices.tests.test_services_online import OnlineBase


def manual(**extra):
    row = {"name": "Repair", "quantity": 1, "unit_price": 1000}
    row.update(extra)
    return row


class LinesErrorMixin:
    """A failed call has one error under `lines` and leaves nothing."""

    def assert_lines_error(self, run):
        with self.assertRaises(ValidationError) as ctx:
            run()
        self.assertEqual(list(ctx.exception.detail), ["lines"])
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)


class ManualIssueTests(LinesErrorMixin, HeaderBase):
    def sale(self, lines):
        return services.issue_invoice(
            actor=self.actor,
            kind=rules.KIND_SALE,
            store=self.store,
            lines=lines,
        )

    def test_sale_takes_a_line_without_a_variant(self):
        invoice = self.sale([manual()])
        self.assertEqual(invoice.total, 1000)
        self.assertEqual(Invoice.objects.count(), 1)

    def test_purchase_rejects_the_line(self):
        self.assert_lines_error(
            lambda: self.issue([manual()], kind=rules.KIND_PURCHASE)
        )

    def test_row_with_neither_name_nor_variant_is_rejected(self):
        row = {"quantity": 1, "unit_price": 1000}
        self.assert_lines_error(lambda: self.sale([row]))

    def test_keys_of_a_catalog_line_are_rejected(self):
        extras = {
            "variant": self.variant,
            "discount_amount": 100,
            "warehouse": self.warehouse,
            "seller_store": self.store,
            "sku": "X1",
        }
        for key, value in extras.items():
            with self.subTest(key=key):
                row = manual(**{key: value})
                self.assert_lines_error(lambda: self.sale([row]))


class ManualOnlineTests(LinesErrorMixin, OnlineBase):
    def test_online_invoice_rejects_the_line(self):
        self.assert_lines_error(lambda: self.issue_online([manual()]))