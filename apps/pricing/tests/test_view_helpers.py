from django.test import SimpleTestCase

from apps.pricing.exceptions import PricingValidationError
from apps.pricing.view_helpers import parse_bool, reject_fields


class ParseBoolTests(SimpleTestCase):
    def test_none_and_empty_give_none(self):
        self.assertIsNone(parse_bool(None, "is_active"))
        self.assertIsNone(parse_bool("", "is_active"))

    def test_true_values(self):
        for value in ("true", "True", "TRUE", "1"):
            with self.subTest(value=value):
                self.assertIs(parse_bool(value, "is_active"), True)

    def test_false_values(self):
        for value in ("false", "False", "FALSE", "0"):
            with self.subTest(value=value):
                self.assertIs(parse_bool(value, "is_active"), False)

    def test_invalid_value_raises(self):
        for value in ("yes", "2", "truee"):
            with self.subTest(value=value):
                with self.assertRaises(PricingValidationError):
                    parse_bool(value, "is_active")


class RejectFieldsTests(SimpleTestCase):
    def test_rejects_listed_fields(self):
        with self.assertRaises(PricingValidationError) as context:
            reject_fields({"code": "USD", "name": "x"}, ["code", "is_base"])
        self.assertIn("code", str(context.exception.detail))

    def test_allows_other_fields(self):
        reject_fields({"name": "x"}, ["code", "is_base"])