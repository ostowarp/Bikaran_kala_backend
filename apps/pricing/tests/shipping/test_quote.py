"""Tests of get_shipping_quote: free threshold and platform default."""

from django.test import TestCase

from apps.inventory.tests.warehouses.base import make_warehouse
from apps.pricing.exceptions import (
    PricingValidationError,
    ShippingRouteNotPricedError,
)
from apps.pricing.models import PlatformShippingSettings
from apps.pricing.shipping.quote import (
    SOURCE_DEFAULT,
    SOURCE_FREE,
    get_shipping_quote,
)
from apps.pricing.tests.shipping.base import (
    ALBORZ,
    FARS,
    KARAJ,
    SHIRAZ,
    TEHRAN,
    make_rate,
)

THRESHOLD = 4000000
DEFAULT = 180000


def set_values(default=None, threshold=None):
    return PlatformShippingSettings.objects.create(
        id=1,
        default_amount_rial=default,
        free_threshold_rial=threshold,
    )


class QuoteBase(TestCase):
    def setUp(self):
        self.warehouse = make_warehouse(province=FARS, city=SHIRAZ)

    def quote(self, value, **changes):
        args = {
            "origin_warehouse": self.warehouse,
            "destination_province": ALBORZ,
            "destination_city": KARAJ,
            "shipment_value_rial": value,
        }
        args.update(changes)
        return get_shipping_quote(**args)


class FreeThresholdTests(QuoteBase):
    def test_value_equal_to_threshold_is_free(self):
        set_values(DEFAULT, THRESHOLD)
        result = self.quote(THRESHOLD)
        self.assertEqual(result.amount_rial, 0)
        self.assertEqual(result.source, SOURCE_FREE)

    def test_value_above_threshold_is_free(self):
        set_values(DEFAULT, THRESHOLD)
        result = self.quote(THRESHOLD + 1000000)
        self.assertEqual(result.amount_rial, 0)
        self.assertEqual(result.source, SOURCE_FREE)

    def test_value_just_below_threshold_pays_default(self):
        set_values(DEFAULT, THRESHOLD)
        result = self.quote(THRESHOLD - 1)
        self.assertEqual(result.amount_rial, DEFAULT)
        self.assertEqual(result.source, SOURCE_DEFAULT)

    def test_free_even_if_default_is_not_set(self):
        set_values(None, THRESHOLD)
        result = self.quote(THRESHOLD)
        self.assertEqual(result.amount_rial, 0)
        self.assertEqual(result.source, SOURCE_FREE)

    def test_threshold_off_is_never_free(self):
        set_values(DEFAULT, None)
        result = self.quote(10**12)
        self.assertEqual(result.amount_rial, DEFAULT)
        self.assertEqual(result.source, SOURCE_DEFAULT)


class DefaultAmountTests(QuoteBase):
    def test_default_amount_is_returned(self):
        set_values(DEFAULT)
        result = self.quote(1000)
        self.assertEqual(result.amount_rial, DEFAULT)
        self.assertEqual(result.source, SOURCE_DEFAULT)

    def test_result_unpacks_as_a_pair(self):
        set_values(DEFAULT)
        amount, source = self.quote(1000)
        self.assertEqual((amount, source), (DEFAULT, SOURCE_DEFAULT))

    def test_zero_value_pays_default(self):
        set_values(DEFAULT, THRESHOLD)
        self.assertEqual(self.quote(0).amount_rial, DEFAULT)

    def test_explicit_zero_default_is_allowed(self):
        set_values(0)
        result = self.quote(1000)
        self.assertEqual(result.amount_rial, 0)
        self.assertEqual(result.source, SOURCE_DEFAULT)

    def test_destination_does_not_change_the_default(self):
        set_values(DEFAULT)
        result = self.quote(
            1000, destination_province=TEHRAN, destination_city=TEHRAN
        )
        self.assertEqual(result.amount_rial, DEFAULT)

    def test_old_rate_table_is_ignored(self):
        make_rate(50000, destination_province=ALBORZ)
        set_values(DEFAULT)
        self.assertEqual(self.quote(1000).amount_rial, DEFAULT)

    def test_no_settings_row_raises_a_400_error(self):
        with self.assertRaises(ShippingRouteNotPricedError) as caught:
            self.quote(1000)
        self.assertEqual(caught.exception.status_code, 400)

    def test_default_not_set_raises_a_400_error(self):
        set_values(None, THRESHOLD)
        with self.assertRaises(ShippingRouteNotPricedError) as caught:
            self.quote(THRESHOLD - 1)
        self.assertEqual(caught.exception.status_code, 400)

    def test_quote_never_creates_the_settings_row(self):
        with self.assertRaises(ShippingRouteNotPricedError):
            self.quote(1000)
        self.assertFalse(PlatformShippingSettings.objects.exists())


class ShipmentValueTests(QuoteBase):
    def test_invalid_values_are_rejected(self):
        set_values(DEFAULT, THRESHOLD)
        for bad in (-1, True, 1.5, "100", None):
            with self.subTest(value=bad):
                with self.assertRaises(PricingValidationError):
                    self.quote(bad)

    def test_value_is_checked_before_the_settings(self):
        with self.assertRaises(PricingValidationError):
            self.quote(-1)