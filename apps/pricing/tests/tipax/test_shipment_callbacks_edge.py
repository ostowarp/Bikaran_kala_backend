"""Callback urls that the url parser itself refuses.

The parser raises ValueError for some broken urls. They must be
refused, not accepted.
"""

from django.test import SimpleTestCase

from apps.pricing.shipping.tipax import shipment_rules as rules

BROKEN = (
    "https://[::1/ok",
    "https://example.com]/ok",
)


class ParserErrorTests(SimpleTestCase):
    def test_parser_errors_are_rejected(self):
        for value in BROKEN:
            with self.subTest(value=value):
                with self.assertRaises(rules.ShipmentRuleError):
                    rules.clean_callback_url(value)