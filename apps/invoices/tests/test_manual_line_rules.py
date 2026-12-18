"""Tests of the rules of a manual (service) invoice line."""
import unittest

from apps.invoices import rules


class ManualNameTests(unittest.TestCase):
    def test_limits_are_kept(self):
        self.assertEqual(rules.MAX_MANUAL_NAME_LENGTH, 255)
        self.assertEqual(rules.MAX_UNIT_NAME_LENGTH, 100)

    def test_name_at_the_limit_is_accepted(self):
        name = "x" * rules.MAX_MANUAL_NAME_LENGTH
        self.assertEqual(rules.clean_manual_name(name), name)

    def test_name_over_the_limit_is_rejected(self):
        name = "x" * (rules.MAX_MANUAL_NAME_LENGTH + 1)
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_manual_name(name)

    def test_empty_name_is_rejected(self):
        for bad in ("", None):
            with self.subTest(bad=bad):
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.clean_manual_name(bad)

    def test_name_is_kept(self):
        self.assertEqual(rules.clean_manual_name("Repair"), "Repair")


class UnitNameTests(unittest.TestCase):
    def test_unit_at_the_limit_is_accepted(self):
        unit = "x" * rules.MAX_UNIT_NAME_LENGTH
        self.assertEqual(rules.clean_unit_name(unit), unit)

    def test_unit_over_the_limit_is_rejected(self):
        unit = "x" * (rules.MAX_UNIT_NAME_LENGTH + 1)
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_unit_name(unit)

    def test_unit_is_optional(self):
        for empty in ("", None):
            with self.subTest(empty=empty):
                self.assertFalse(rules.clean_unit_name(empty))