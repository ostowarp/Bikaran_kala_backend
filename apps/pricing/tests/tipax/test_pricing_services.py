"""Building the Pricing request and reading the answer. No network."""

import math

from django.test import SimpleTestCase

from apps.pricing.shipping.tipax.errors import TipaxBadResponseError
from apps.pricing.shipping.tipax.pricing_services import (
    RATE_KEYS,
    build_package,
    pick_rate,
    quote_packages,
    rate_amount,
)

REQUIRED = (
    "origin_city_id",
    "destination_city_id",
    "service_id",
    "payment_type",
    "pickup_type",
    "distribution_type",
)
OPTIONAL = ("weight", "package_value", "length", "width", "height")


def args(**changes):
    values = {
        "origin_city_id": 1262,
        "destination_city_id": 1565,
        "service_id": 3,
        "payment_type": 10,
        "pickup_type": 1,
        "distribution_type": 1,
    }
    values.update(changes)
    return values


def rate(service_id, final_price):
    return {"serviceId": service_id, "finalPrice": final_price}


def package(service_id):
    return build_package(**args(service_id=service_id))


class FakeClient:
    def __init__(self, rows):
        self.rows = rows
        self.received = []

    def get_prices(self, package_inputs):
        self.received.append(package_inputs)
        return self.rows


class BuildPackageTests(SimpleTestCase):
    def test_required_fields_only(self):
        self.assertEqual(
            build_package(**args()),
            {
                "origin": {"cityId": 1262},
                "destination": {"cityId": 1565},
                "serviceId": 3,
                "paymentType": 10,
                "pickupType": 1,
                "distributionType": 1,
            },
        )

    def test_optional_fields(self):
        result = build_package(
            **args(
                weight=1.5,
                package_value=200000,
                length=10,
                width=20,
                height=30,
            )
        )
        self.assertEqual(result["weight"], 1.5)
        self.assertEqual(result["packageValue"], 200000)
        self.assertEqual(result["length"], 10)
        self.assertEqual(result["width"], 20)
        self.assertEqual(result["height"], 30)

    def test_zero_is_kept(self):
        result = build_package(**args(weight=0))
        self.assertIn("weight", result)
        self.assertEqual(result["weight"], 0)

    def test_ids_must_be_integers(self):
        for name in REQUIRED:
            for value in ("1", 1.5, True, None):
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        build_package(**args(**{name: value}))

    def test_optional_numbers_must_be_valid(self):
        bad = ("1", True, -1, math.nan, math.inf)
        for name in OPTIONAL:
            for value in bad:
                with self.subTest(name=name, value=value):
                    with self.assertRaises(ValueError):
                        build_package(**args(**{name: value}))


class PickRateTests(SimpleTestCase):
    def test_every_group_is_searched(self):
        for key in RATE_KEYS:
            with self.subTest(key=key):
                row = {key: rate(5, 10)}
                self.assertEqual(pick_rate(row, 5), rate(5, 10))

    def test_the_service_decides(self):
        row = {"regularRate": rate(1, 10), "expressRate": rate(3, 20)}
        self.assertEqual(pick_rate(row, 3), rate(3, 20))

    def test_an_empty_group_is_skipped(self):
        row = {"regularRate": None, "expressRate": rate(3, 20)}
        self.assertEqual(pick_rate(row, 3), rate(3, 20))

    def test_service_not_in_the_row(self):
        with self.assertRaises(TipaxBadResponseError):
            pick_rate({"regularRate": rate(1, 10)}, 3)
        with self.assertRaises(TipaxBadResponseError):
            pick_rate({}, 3)

    def test_unknown_group_is_ignored(self):
        with self.assertRaises(TipaxBadResponseError):
            pick_rate({"otherRate": rate(3, 10)}, 3)


class RateAmountTests(SimpleTestCase):
    def test_rounding(self):
        cases = ((150000.0, 150000), (150000.4, 150000), (0.5, 1), (99, 99))
        for value, expected in cases:
            with self.subTest(value=value):
                result = rate_amount({"finalPrice": value})
                self.assertEqual(result, expected)
                self.assertIsInstance(result, int)

    def test_half_goes_up(self):
        self.assertEqual(rate_amount({"finalPrice": 2.5}), 3)
        self.assertEqual(rate_amount({"finalPrice": 150000.5}), 150001)

    def test_zero_is_valid(self):
        self.assertEqual(rate_amount({"finalPrice": 0}), 0)

    def test_bad_values(self):
        bad = ("100", None, True, -1, math.nan, math.inf)
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(TipaxBadResponseError):
                    rate_amount({"finalPrice": value})

    def test_missing_price(self):
        with self.assertRaises(TipaxBadResponseError):
            rate_amount({})


class QuoteTests(SimpleTestCase):
    def test_one_package(self):
        client = FakeClient([{"regularRate": rate(3, 1000.0)}])
        packages = [package(3)]
        self.assertEqual(quote_packages(client, packages), 1000)
        self.assertEqual(client.received, [packages])

    def test_packages_are_summed(self):
        rows = [
            {"regularRate": rate(3, 1000.0)},
            {"expressRate": rate(4, 2500)},
        ]
        client = FakeClient(rows)
        self.assertEqual(
            quote_packages(client, [package(3), package(4)]), 3500
        )

    def test_each_package_is_rounded_before_the_sum(self):
        rows = [
            {"regularRate": rate(3, 100.4)},
            {"regularRate": rate(3, 100.4)},
        ]
        client = FakeClient(rows)
        self.assertEqual(
            quote_packages(client, [package(3), package(3)]), 200
        )

    def test_rows_follow_the_order_of_the_packages(self):
        rows = [
            {"regularRate": rate(3, 1000.0)},
            {"expressRate": rate(4, 2500)},
        ]
        client = FakeClient(rows)
        with self.assertRaises(TipaxBadResponseError):
            quote_packages(client, [package(4), package(3)])

    def test_wrong_number_of_rows(self):
        row = {"regularRate": rate(3, 1000.0)}
        for rows in ([], [row, row]):
            with self.subTest(rows=len(rows)):
                client = FakeClient(rows)
                with self.assertRaises(TipaxBadResponseError):
                    quote_packages(client, [package(3)])

    def test_service_missing_in_the_answer(self):
        client = FakeClient([{"regularRate": rate(1, 1000.0)}])
        with self.assertRaises(TipaxBadResponseError):
            quote_packages(client, [package(3)])

    def test_no_packages(self):
        client = FakeClient([])
        with self.assertRaises(ValueError):
            quote_packages(client, [])
        self.assertEqual(client.received, [])