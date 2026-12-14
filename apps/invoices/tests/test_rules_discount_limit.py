"""Tests of the upper bound check in clean_discount_amount."""
from decimal import Decimal

from django.test import SimpleTestCase

from apps.invoices import rules


class DiscountLimitRuleTests(SimpleTestCase):
    def test_huge_discount_raises_rule_error_not_invalid_operation(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_discount_amount("1e40", max_allowed=Decimal("1000"))

    def test_discount_above_limit_is_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_discount_amount(1001, max_allowed=Decimal("1000"))

    def test_discount_equal_to_limit_is_accepted(self):
        result = rules.clean_discount_amount(
            "1000", max_allowed=Decimal("1000")
        )
        self.assertEqual(result, Decimal("1000"))

    def test_valid_discount_is_quantized_to_one_rial(self):
        result = rules.clean_discount_amount(
            "500.00", max_allowed=Decimal("1000")
        )
        self.assertEqual(result, Decimal("500"))
        self.assertEqual(result.as_tuple().exponent, 0)