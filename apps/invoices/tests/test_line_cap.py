"""The money limit of one invoice line."""

import unittest
from decimal import Decimal

from apps.invoices import rules

HALF_CAP_PRICE = 50000000000000


class TestLineAmountCap(unittest.TestCase):
    def test_base_below_cap_is_allowed(self):
        result = rules.calculate_line_amounts(
            quantity=10, unit_price=rules.MAX_UNIT_PRICE
        )
        self.assertEqual(
            result["base_amount"], Decimal("999999999999990")
        )

    def test_base_exactly_at_cap_is_allowed(self):
        result = rules.calculate_line_amounts(
            quantity=20, unit_price=HALF_CAP_PRICE
        )
        self.assertEqual(result["base_amount"], rules.MAX_LINE_AMOUNT)

    def test_base_above_cap_is_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.calculate_line_amounts(
                quantity=20, unit_price=HALF_CAP_PRICE + 1
            )

    def test_big_quantity_and_price_are_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.calculate_line_amounts(
                quantity=rules.MAX_QUANTITY,
                unit_price=rules.MAX_UNIT_PRICE,
            )

    def test_line_with_full_tax_is_twice_the_cap(self):
        result = rules.calculate_line_amounts(
            quantity=20, unit_price=HALF_CAP_PRICE, tax_percent=100
        )
        self.assertEqual(
            result["line_total"], Decimal("2000000000000000")
        )

    def test_worst_invoice_fits_in_database_column(self):
        worst = (
            rules.MAX_LINE_AMOUNT * 2 * rules.MAX_LINES_PER_INVOICE
        )
        self.assertLess(worst, 2**63)