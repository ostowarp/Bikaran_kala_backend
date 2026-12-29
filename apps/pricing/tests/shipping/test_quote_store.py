"""A store free-shipping threshold replaces the platform one."""

from apps.pricing.shipping.quote import SOURCE_DEFAULT, SOURCE_FREE
from apps.pricing.tests.shipping.test_quote import (
    DEFAULT,
    QuoteBase,
    set_values,
)

STORE_THRESHOLD = 1000000


class StoreThresholdQuoteTests(QuoteBase):
    def test_store_threshold_met_ships_free_without_platform(self):
        set_values(DEFAULT, None)
        result = self.quote(
            STORE_THRESHOLD, store_threshold_rial=STORE_THRESHOLD
        )
        self.assertEqual(result.amount_rial, 0)
        self.assertEqual(result.source, SOURCE_FREE)

    def test_store_threshold_above_value_pays_default(self):
        set_values(DEFAULT, None)
        result = self.quote(
            STORE_THRESHOLD - 1, store_threshold_rial=STORE_THRESHOLD
        )
        self.assertEqual(result.amount_rial, DEFAULT)
        self.assertEqual(result.source, SOURCE_DEFAULT)

    def test_store_threshold_overrides_lower_platform_threshold(self):
        set_values(DEFAULT, 500000)
        result = self.quote(
            STORE_THRESHOLD, store_threshold_rial=STORE_THRESHOLD + 1
        )
        self.assertEqual(result.amount_rial, DEFAULT)
        self.assertEqual(result.source, SOURCE_DEFAULT)

    def test_store_threshold_overrides_higher_platform_threshold(self):
        set_values(DEFAULT, STORE_THRESHOLD * 10)
        result = self.quote(
            STORE_THRESHOLD, store_threshold_rial=STORE_THRESHOLD
        )
        self.assertEqual(result.amount_rial, 0)
        self.assertEqual(result.source, SOURCE_FREE)

    def test_none_store_threshold_keeps_platform_threshold(self):
        set_values(DEFAULT, 500000)
        result = self.quote(500000, store_threshold_rial=None)
        self.assertEqual(result.amount_rial, 0)
        self.assertEqual(result.source, SOURCE_FREE)