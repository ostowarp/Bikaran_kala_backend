"""Tests of the receiver rules of an online invoice."""
import unittest

from apps.invoices import rules

PERSIAN_PHONE = (
    "\u06f0\u06f9\u06f1\u06f2\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7"
)
GOOD_PHONE = "09121234567"


def receiver(**extra):
    """Valid receiver values; tests override one value at a time."""
    data = {
        "name": "Maryam",
        "phone": GOOD_PHONE,
        "province": "Tehran",
        "city": "Tehran",
        "address": "Valiasr St",
        "postal_code": "",
    }
    data.update(extra)
    return data


class TestValidateReceiver(unittest.TestCase):
    def test_valid_receiver_uses_invoice_column_names(self):
        result = rules.validate_receiver(**receiver())
        self.assertEqual(
            result,
            {
                "counterparty_name": "Maryam",
                "counterparty_phone": GOOD_PHONE,
                "delivery_province": "Tehran",
                "delivery_city": "Tehran",
                "delivery_address": "Valiasr St",
                "delivery_postal_code": "",
            },
        )

    def test_text_is_trimmed_and_spaces_collapsed(self):
        values = receiver(name="  Maryam   Ahmadi ", city=" Tehran  ")
        result = rules.validate_receiver(**values)
        self.assertEqual(result["counterparty_name"], "Maryam Ahmadi")
        self.assertEqual(result["delivery_city"], "Tehran")

    def test_phone_formats_are_normalised(self):
        samples = [
            "+989121234567",
            "+98 912 123 4567",
            "00989121234567",
            "989121234567",
            "9121234567",
            "0912 123 4567",
            "0912-123-4567",
            PERSIAN_PHONE,
        ]
        for sample in samples:
            with self.subTest(phone=sample):
                values = receiver(phone=sample)
                result = rules.validate_receiver(**values)
                phone = result["counterparty_phone"]
                self.assertEqual(phone, GOOD_PHONE)

    def test_non_mobile_phone_raises(self):
        samples = [
            None,
            "",
            "   ",
            "02112345678",
            "0912123456",
            "091212345678",
            "98912123456",
            "0912123456a",
            "abc",
        ]
        for sample in samples:
            with self.subTest(phone=sample):
                values = receiver(phone=sample)
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.validate_receiver(**values)

    def test_required_text_fields_raise_when_empty(self):
        for field in ("name", "province", "city", "address"):
            for empty in (None, "", "   "):
                with self.subTest(field=field, value=empty):
                    values = receiver(**{field: empty})
                    with self.assertRaises(rules.InvoiceRuleError):
                        rules.validate_receiver(**values)

    def test_too_long_values_raise(self):
        for field, limit in self.limits().items():
            with self.subTest(field=field):
                values = receiver(**{field: "1" * (limit + 1)})
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.validate_receiver(**values)

    def test_values_at_the_limit_are_accepted(self):
        for field, limit in self.limits().items():
            with self.subTest(field=field):
                values = receiver(**{field: "1" * limit})
                result = rules.validate_receiver(**values)
                self.assertEqual(len(result) > 0, True)

    def test_postal_code_is_optional(self):
        for empty in (None, "", "  "):
            with self.subTest(value=empty):
                values = receiver(postal_code=empty)
                result = rules.validate_receiver(**values)
                self.assertEqual(result["delivery_postal_code"], "")

    @staticmethod
    def limits():
        return {
            "name": rules.MAX_NAME_LENGTH,
            "province": rules.MAX_PROVINCE_CITY_LENGTH,
            "city": rules.MAX_PROVINCE_CITY_LENGTH,
            "address": rules.MAX_ADDRESS_LENGTH,
            "postal_code": rules.MAX_POSTAL_CODE_LENGTH,
        }