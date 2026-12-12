"""Tests for the identity rules of the platform."""
import unittest

from apps.invoices import rules

FULL = {
    "name": "Bikaran",
    "address": "Tehran, Valiasr St",
    "phone": "02112345678",
    "postal_code": "1234567890",
    "economic_code": "411111111111",
}


def clean(**values):
    data = dict(FULL)
    data.update(values)
    return rules.clean_platform_profile(**data)


class TestPlatformProfileRules(unittest.TestCase):
    def test_full_valid_input_is_returned(self):
        self.assertEqual(clean(), FULL)

    def test_result_has_only_the_model_columns(self):
        self.assertEqual(set(clean()), set(FULL))

    def test_only_the_name_is_required(self):
        done = rules.clean_platform_profile(name="Bikaran")
        self.assertEqual(done["name"], "Bikaran")
        for key in ("address", "phone", "postal_code", "economic_code"):
            with self.subTest(key=key):
                self.assertEqual(done[key], "")

    def test_empty_name_is_rejected(self):
        for value in ("", "   ", None):
            with self.subTest(value=value):
                with self.assertRaises(rules.InvoiceRuleError):
                    clean(name=value)

    def test_texts_are_trimmed_and_collapsed(self):
        done = clean(name="  Big   Bikaran  ", phone=" 021 ")
        self.assertEqual(done["name"], "Big Bikaran")
        self.assertEqual(done["phone"], "021")

    def test_name_limit(self):
        longest = "n" * rules.MAX_NAME_LENGTH
        self.assertEqual(clean(name=longest)["name"], longest)
        with self.assertRaises(rules.InvoiceRuleError):
            clean(name=longest + "n")

    def test_optional_limits(self):
        limits = {
            "address": rules.MAX_ADDRESS_LENGTH,
            "phone": rules.MAX_PHONE_LENGTH,
            "postal_code": rules.MAX_POSTAL_CODE_LENGTH,
            "economic_code": rules.MAX_ECONOMIC_CODE_LENGTH,
        }
        for key, limit in limits.items():
            with self.subTest(key=key):
                self.assertEqual(clean(**{key: "1" * limit})[key], "1" * limit)
                with self.assertRaises(rules.InvoiceRuleError):
                    clean(**{key: "1" * (limit + 1)})

    def test_none_is_accepted_for_optional_values(self):
        done = clean(address=None, phone=None, postal_code=None)
        self.assertEqual(done["address"], "")
        self.assertEqual(done["phone"], "")
        self.assertEqual(done["postal_code"], "")