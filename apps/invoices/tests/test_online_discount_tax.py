"""Tests of the discount with tax and of bad rows in an online order."""
from rest_framework.exceptions import ValidationError

from apps.invoices.tests.test_online_discount_cancel import (
    DiscountCancelBase,
)
from apps.invoices.tests.test_online_preview_match import MatchBase


class TaxDiscountBase(DiscountCancelBase):
    taxed = MatchBase.taxed


class BadRowTests(TaxDiscountBase):
    def test_bad_quantity_with_a_discount_is_reported(self):
        self.discount(20)
        for quantity in ("abc", "0", -1):
            with self.subTest(quantity=quantity):
                with self.assertRaises(ValidationError):
                    self.preview([self.item_row(quantity=quantity)])

    def test_client_discount_on_an_undiscounted_row_is_ignored(self):
        row = self.item_row(quantity=2, unit_price=1, discount_amount=99)
        lines, totals = self.preview([row])
        self.assertEqual(lines[0].unit_price, 100000)
        self.assertEqual(lines[0].discount_amount, 0)
        self.assertEqual(totals["discount_total"], 0)
        self.assertEqual(totals["total"], 240000)


class TaxDiscountTests(TaxDiscountBase):
    def test_tax_is_taken_from_the_net_after_the_discount(self):
        self.taxed(self.variant)
        self.discount(20)
        lines, totals = self.preview([self.item_row(quantity=2)])
        self.assertEqual(lines[0].discount_amount, 40000)
        self.assertEqual(lines[0].line_total, 160000)
        self.assertEqual(lines[0].tax_amount, 14545)
        self.assertEqual(totals["tax_total"], 14545)
        self.assertEqual(totals["total"], 200000)

    def test_order_with_tax_equals_the_preview(self):
        self.taxed(self.variant)
        self.discount(30)
        rows = [self.item_row(quantity=3)]
        lines, totals = self.preview(rows)
        invoice, _reference = self.place(rows, total=totals["total"])
        saved = invoice.lines.get()
        self.assertEqual(saved.discount_amount, lines[0].discount_amount)
        self.assertEqual(saved.tax_amount, lines[0].tax_amount)
        self.assertEqual(saved.line_total, lines[0].line_total)
        self.assertEqual(invoice.tax_total, totals["tax_total"])
        self.assertEqual(invoice.total, totals["total"])

    def test_part_cancels_with_tax_pay_back_the_whole_total(self):
        self.taxed(self.variant)
        second, other = self.second_seller()
        self.taxed(second, other, online="5")
        self.discount(50, second, other)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        _lines, totals = self.preview(rows)
        self.assertEqual(totals["total"], 230000)
        invoice, _ref = self.place(rows, total=totals["total"])
        self.store_cancel(invoice, store=other)
        self.store_cancel(invoice)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, "void")
        self.assertEqual(invoice.refunded_total, invoice.total)