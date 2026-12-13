"""Tests for the line display options of the platform print config."""
import unittest

from apps.invoices import rules

LINE_KEYS = ("show_line_image", "show_line_barcode", "show_line_sku")


def validate(**invoice):
    return rules.validate_platform_print_config({"invoice": invoice})


class TestPlatformLineOptions(unittest.TestCase):
    def test_defaults_are_all_off(self):
        inv = rules.default_platform_config()["invoice"]
        for key in LINE_KEYS:
            with self.subTest(key=key):
                self.assertIs(inv[key], False)

    def test_missing_keys_use_defaults(self):
        done = validate()
        for key in LINE_KEYS:
            with self.subTest(key=key):
                self.assertIs(done["invoice"][key], False)

    def test_each_key_can_be_turned_on_alone(self):
        for key in LINE_KEYS:
            with self.subTest(key=key):
                done = validate(**{key: True})
                self.assertIs(done["invoice"][key], True)
                for other in LINE_KEYS:
                    if other != key:
                        self.assertIs(done["invoice"][other], False)

    def test_all_keys_can_be_turned_on_together(self):
        done = validate(**{key: True for key in LINE_KEYS})
        for key in LINE_KEYS:
            with self.subTest(key=key):
                self.assertIs(done["invoice"][key], True)

    def test_non_bool_values_are_rejected(self):
        for key in LINE_KEYS:
            for value in ("yes", 1, 0, None, []):
                with self.subTest(key=key, value=value):
                    with self.assertRaises(rules.InvoiceRuleError):
                        validate(**{key: value})

    def test_error_names_the_key(self):
        with self.assertRaises(rules.InvoiceRuleError) as ctx:
            validate(show_line_sku="x")
        self.assertIn("show_line_sku", str(ctx.exception))