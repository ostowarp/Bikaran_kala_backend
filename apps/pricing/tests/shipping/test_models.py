from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.pricing.models import ShippingRate
from apps.pricing.tests.shipping.base import (
    ALBORZ,
    FARS,
    KARAJ,
    SHIRAZ,
    SHIRAZ_ARABIC,
    TEHRAN,
    make_rate,
)


class ShippingRateConstraintTests(TestCase):
    def test_negative_amount_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_rate(amount=-1)

    def test_zero_amount_is_allowed(self):
        rate = make_rate(amount=0)
        self.assertEqual(rate.amount_rial, 0)

    def test_origin_city_without_province_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_rate(origin_city=SHIRAZ)

    def test_destination_city_without_province_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_rate(destination_city=KARAJ)

    def test_city_with_province_is_allowed(self):
        rate = make_rate(
            origin_province=FARS,
            origin_city=SHIRAZ,
            destination_province=ALBORZ,
            destination_city=KARAJ,
        )
        self.assertEqual(rate.origin_city, SHIRAZ)
        self.assertEqual(rate.destination_city, KARAJ)

    def test_two_active_rates_for_same_route_are_rejected(self):
        make_rate(destination_province=ALBORZ)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_rate(5, destination_province=ALBORZ)

    def test_inactive_duplicate_is_allowed(self):
        make_rate(destination_province=ALBORZ)
        second = make_rate(destination_province=ALBORZ, is_active=False)
        self.assertFalse(second.is_active)

    def test_same_province_with_a_city_is_another_route(self):
        make_rate(destination_province=ALBORZ)
        make_rate(destination_province=ALBORZ, destination_city=KARAJ)
        self.assertEqual(ShippingRate.objects.count(), 2)


class ShippingRateSaveTests(TestCase):
    def test_create_normalizes_arabic_letters_and_spaces(self):
        rate = make_rate(
            origin_province="  " + FARS + " ",
            origin_city=SHIRAZ_ARABIC,
        )
        rate.refresh_from_db()
        self.assertEqual(rate.origin_province, FARS)
        self.assertEqual(rate.origin_city, SHIRAZ)

    def test_save_with_update_fields_still_normalizes(self):
        rate = make_rate(destination_province=ALBORZ)
        rate.destination_province = SHIRAZ_ARABIC
        rate.save(update_fields=["updated_at"])
        rate.refresh_from_db()
        self.assertEqual(rate.destination_province, SHIRAZ)

    def test_str_contains_the_amount(self):
        rate = make_rate(123456, origin_province=TEHRAN)
        self.assertIn("123456", str(rate))