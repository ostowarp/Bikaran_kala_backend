"""Pricing request and rate groups with distinct values. No network."""

from django.test import SimpleTestCase

from apps.pricing.shipping.tipax.pricing_services import (
    build_package,
    pick_rate,
)

GROUPS = (
    "regularRate",
    "regularPlusRate",
    "expressRate",
    "sameDayExpressRate",
    "airExpressRate",
)


class DistinctValuesTests(SimpleTestCase):
    def test_every_field_goes_to_its_own_key(self):
        result = build_package(
            origin_city_id=1262,
            destination_city_id=1565,
            service_id=3,
            payment_type=10,
            pickup_type=2,
            distribution_type=4,
        )
        self.assertEqual(
            result,
            {
                "origin": {"cityId": 1262},
                "destination": {"cityId": 1565},
                "serviceId": 3,
                "paymentType": 10,
                "pickupType": 2,
                "distributionType": 4,
            },
        )

    def test_the_five_rate_groups_of_the_api(self):
        for key in GROUPS:
            with self.subTest(key=key):
                rate = {"serviceId": 7, "finalPrice": 5}
                self.assertEqual(pick_rate({key: rate}, 7), rate)