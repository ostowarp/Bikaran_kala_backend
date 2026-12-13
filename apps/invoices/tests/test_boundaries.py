"""Boundary tests: the exact limit values of the invoice rules."""

import unittest
from decimal import Decimal

from apps.invoices import rules
from apps.invoices.tests.test_services_header import HeaderBase


class QuantityBoundaryTests(unittest.TestCase):
    def test_max_quantity_is_allowed(self):
        result = rules.clean_quantity("999999999.999")
        self.assertEqual(result, rules.MAX_QUANTITY)

    def test_above_max_quantity_is_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_quantity("1000000000")


class UnitPriceBoundaryTests(unittest.TestCase):
    def test_zero_price_is_allowed(self):
        for value in (0, "0"):
            with self.subTest(value=value):
                result = rules.clean_unit_price(value)
                self.assertEqual(result, Decimal("0"))

    def test_negative_price_is_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_unit_price(-1)


class DiscountBoundaryTests(unittest.TestCase):
    def test_discount_equal_to_base_is_allowed(self):
        result = rules.clean_discount_amount(
            100, max_allowed=Decimal("100")
        )
        self.assertEqual(result, Decimal("100"))

    def test_discount_one_rial_above_base_is_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_discount_amount(101, max_allowed=Decimal("100"))

    def test_full_discount_makes_line_total_zero(self):
        result = rules.calculate_line_amounts(
            quantity=1, unit_price=100, discount_amount=100
        )
        self.assertEqual(result["net_amount"], Decimal("0"))
        self.assertEqual(result["line_total"], Decimal("0"))


class RoundingBoundaryTests(unittest.TestCase):
    def test_half_rial_rounds_up(self):
        self.assertEqual(rules.round_rial(Decimal("2.5")), Decimal("3"))
        self.assertEqual(rules.round_rial(Decimal("0.5")), Decimal("1"))

    def test_below_and_above_half(self):
        self.assertEqual(rules.round_rial(Decimal("2.4")), Decimal("2"))
        self.assertEqual(rules.round_rial(Decimal("2.6")), Decimal("3"))

    def test_line_base_uses_half_up(self):
        result = rules.calculate_line_amounts(
            quantity="0.5", unit_price=1
        )
        self.assertEqual(result["base_amount"], Decimal("1"))


class LineCountBoundaryTests(HeaderBase):
    def test_exactly_max_lines_is_allowed(self):
        count = rules.MAX_LINES_PER_INVOICE
        lines = [self.line(self.variant)] * count
        invoice = self.issue(lines)
        self.assertEqual(invoice.lines.count(), count)