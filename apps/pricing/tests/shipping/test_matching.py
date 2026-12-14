from django.test import TestCase

from apps.inventory.tests.warehouses.base import make_warehouse
from apps.pricing.exceptions import ShippingRouteNotPricedError
from apps.pricing.shipping import selectors
from apps.pricing.shipping.quote import get_shipping_quote
from apps.pricing.tests.shipping.base import (
    ALBORZ,
    FARS,
    KARAJ,
    SHIRAZ,
    SHIRAZ_ARABIC,
    TEHRAN,
    make_rate,
)


def find(**changes):
    """Search for Tehran/Tehran -> Alborz/Karaj unless changed."""
    route = {
        "origin_province": TEHRAN,
        "origin_city": TEHRAN,
        "destination_province": ALBORZ,
        "destination_city": KARAJ,
    }
    route.update(changes)
    return selectors.find_best_rate(**route)


class FindBestRateTests(TestCase):
    def test_no_rates_gives_none(self):
        self.assertIsNone(find())

    def test_rate_for_any_route_matches_everything(self):
        rate = make_rate(300000)
        self.assertEqual(find(), rate)

    def test_city_rate_beats_province_and_any(self):
        make_rate(300000)
        make_rate(200000, destination_province=ALBORZ)
        city = make_rate(
            100000, destination_province=ALBORZ, destination_city=KARAJ
        )
        self.assertEqual(find(), city)

    def test_province_rate_beats_any_rate(self):
        make_rate(300000)
        province = make_rate(200000, destination_province=ALBORZ)
        self.assertEqual(find(), province)

    def test_destination_is_more_important_than_origin(self):
        make_rate(100000, origin_province=TEHRAN, origin_city=TEHRAN)
        destination = make_rate(200000, destination_province=ALBORZ)
        self.assertEqual(find(), destination)

    def test_origin_breaks_a_tie_on_the_same_destination(self):
        make_rate(200000, destination_province=ALBORZ)
        origin = make_rate(
            150000, origin_province=TEHRAN, destination_province=ALBORZ
        )
        self.assertEqual(find(), origin)

    def test_rate_for_other_destination_is_ignored(self):
        make_rate(100000, destination_province=FARS)
        self.assertIsNone(find())

    def test_rate_for_other_origin_is_ignored(self):
        make_rate(100000, origin_province=FARS)
        self.assertIsNone(find())

    def test_city_name_needs_the_same_province(self):
        make_rate(
            100000, destination_province=FARS, destination_city=KARAJ
        )
        self.assertIsNone(find())

    def test_inactive_rate_is_ignored(self):
        make_rate(100000, is_active=False)
        self.assertIsNone(find())

    def test_inactive_rate_does_not_hide_an_active_one(self):
        make_rate(
            100,
            destination_province=ALBORZ,
            destination_city=KARAJ,
            is_active=False,
        )
        active = make_rate(200000)
        self.assertEqual(find(), active)

    def test_search_values_are_normalized(self):
        rate = make_rate(
            100000, destination_province=FARS, destination_city=SHIRAZ
        )
        found = find(
            destination_province=" " + FARS,
            destination_city=SHIRAZ_ARABIC,
        )
        self.assertEqual(found, rate)

    def test_empty_city_matches_a_province_rate(self):
        rate = make_rate(100000, destination_province=ALBORZ)
        self.assertEqual(find(destination_city=""), rate)

    def test_city_rate_does_not_match_an_empty_city(self):
        make_rate(
            100000, destination_province=ALBORZ, destination_city=KARAJ
        )
        self.assertIsNone(find(destination_city=""))


    def test_city_rate_beats_a_newer_province_rate(self):
        city = make_rate(
            100000, destination_province=ALBORZ, destination_city=KARAJ
        )
        make_rate(200000, destination_province=ALBORZ)
        self.assertEqual(find(), city)

    def test_origin_city_beats_a_newer_origin_province(self):
        make_rate(200000, destination_province=ALBORZ)
        origin_city = make_rate(
            100000,
            origin_province=TEHRAN,
            origin_city=TEHRAN,
            destination_province=ALBORZ,
        )
        make_rate(
            150000, origin_province=TEHRAN, destination_province=ALBORZ
        )
        self.assertEqual(find(), origin_city)

class GetShippingQuoteTests(TestCase):
    def setUp(self):
        self.warehouse = make_warehouse(province=FARS, city=SHIRAZ)

    def quote(self, **changes):
        args = {
            "origin_warehouse": self.warehouse,
            "destination_province": ALBORZ,
            "destination_city": KARAJ,
        }
        args.update(changes)
        return get_shipping_quote(**args)

    def test_returns_the_amount_of_the_best_rate(self):
        make_rate(300000)
        make_rate(120000, origin_province=FARS, destination_province=ALBORZ)
        self.assertEqual(self.quote(), 120000)

    def test_origin_comes_from_the_warehouse(self):
        make_rate(100000, origin_province=TEHRAN)
        make_rate(250000, origin_province=FARS, origin_city=SHIRAZ)
        self.assertEqual(self.quote(), 250000)

    def test_no_rate_raises_a_400_error(self):
        with self.assertRaises(ShippingRouteNotPricedError) as caught:
            self.quote()
        self.assertEqual(caught.exception.status_code, 400)

    def test_other_routes_never_give_free_shipping(self):
        make_rate(0, destination_province=TEHRAN)
        with self.assertRaises(ShippingRouteNotPricedError):
            self.quote()

    def test_explicit_zero_rate_is_free_shipping(self):
        make_rate(0, destination_province=ALBORZ)
        self.assertEqual(self.quote(), 0)