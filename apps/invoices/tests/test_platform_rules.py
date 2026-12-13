"""Tests for platform print configuration: copies and key checks."""
import unittest

from apps.invoices import rules


def validate(**invoice):
    return rules.validate_platform_print_config({"invoice": invoice})


class TestPlatformCopies(unittest.TestCase):
    def test_default_copies_is_buyer_only(self):
        cfg = rules.default_platform_config()
        self.assertEqual(cfg["invoice"]["copies"], ["buyer"])

    def test_default_copies_list_is_not_shared(self):
        first = rules.default_platform_config()
        first["invoice"]["copies"].append("seller")
        second = rules.default_platform_config()
        self.assertEqual(second["invoice"]["copies"], ["buyer"])

    def test_all_three_copies_are_accepted(self):
        done = validate(copies=["platform", "seller", "buyer"])
        self.assertEqual(
            done["invoice"]["copies"], ["platform", "seller", "buyer"]
        )

    def test_missing_copies_uses_default(self):
        done = validate()
        self.assertEqual(done["invoice"]["copies"], ["buyer"])

    def test_empty_copies_is_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            validate(copies=[])

    def test_duplicate_copies_are_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            validate(copies=["buyer", "buyer"])

    def test_unknown_copy_is_rejected(self):
        with self.assertRaises(rules.InvoiceRuleError):
            validate(copies=["store"])

    def test_copies_must_be_a_list(self):
        for value in ("buyer", None, 1, {"buyer": True}):
            with self.subTest(value=value):
                with self.assertRaises(rules.InvoiceRuleError):
                    validate(copies=value)

    def test_copy_items_must_be_text(self):
        for item in (1, True, None, ["buyer"]):
            with self.subTest(item=item):
                with self.assertRaises(rules.InvoiceRuleError):
                    validate(copies=[item])


class TestPlatformUnknownKeys(unittest.TestCase):
    def test_unknown_invoice_key_is_rejected(self):
        keys = ("show_stamp", "show_store_name", "show_seller_name", "x")
        for key in keys:
            with self.subTest(key=key):
                with self.assertRaises(rules.InvoiceRuleError):
                    validate(**{key: True})

    def test_error_names_the_unknown_key(self):
        with self.assertRaises(rules.InvoiceRuleError) as ctx:
            validate(show_stamp=True)
        self.assertIn("show_stamp", str(ctx.exception))

    def test_other_sections_are_dropped(self):
        done = rules.validate_platform_print_config(
            {"receipt": {"title": "x"}}
        )
        self.assertEqual(list(done), ["invoice"])