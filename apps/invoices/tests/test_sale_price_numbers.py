"""Tests of the numbers argument of price_lines."""
from rest_framework.exceptions import ValidationError

from apps.invoices.sales import services
from apps.invoices.tests.sale_price_base import SalePriceBase

ROW_WORD = "\u0631\u062f\u06cc\u0641"


class PriceLineNumbersTests(SalePriceBase):
    def setUp(self):
        super().setUp()
        self.priced = self.make_item()
        self.set_price(self.priced, "100000")
        self.unpriced = self.make_item()

    def prefix(self, number):
        return f"{ROW_WORD} {number}:"

    def errors(self, lines, **extra):
        with self.assertRaises(ValidationError) as ctx:
            services.price_lines(self.store, lines, **extra)
        self.assertEqual(list(ctx.exception.detail), ["lines"])
        return [str(text) for text in ctx.exception.detail["lines"]]

    def test_rows_are_counted_from_one_by_default(self):
        lines = [self.row(self.priced), self.row(self.unpriced)]
        texts = self.errors(lines)
        self.assertEqual(len(texts), 1)
        self.assertTrue(texts[0].startswith(self.prefix(2)))

    def test_numbers_replace_the_row_numbers(self):
        lines = [self.row(self.priced), self.row(self.unpriced)]
        texts = self.errors(lines, numbers=[10, 11])
        self.assertEqual(len(texts), 1)
        self.assertTrue(texts[0].startswith(self.prefix(11)))

    def test_every_bad_line_keeps_its_own_number(self):
        lines = [self.row(self.unpriced), self.row(self.unpriced)]
        texts = self.errors(lines, numbers=[3, 5])
        self.assertEqual(len(texts), 2)
        self.assertTrue(texts[0].startswith(self.prefix(3)))
        self.assertTrue(texts[1].startswith(self.prefix(5)))

    def test_numbers_do_not_change_the_prices(self):
        lines = [self.row(self.priced, quantity="2")]
        plain = services.price_lines(self.store, lines)
        numbered = services.price_lines(self.store, lines, numbers=[4])
        self.assertEqual(plain, numbered)
        self.assertEqual(numbered[0]["unit_price"], 100000)