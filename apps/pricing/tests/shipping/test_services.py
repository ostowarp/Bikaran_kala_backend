from unittest import mock

from django.test import TestCase

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import ShippingRate
from apps.pricing.shipping import services
from apps.pricing.tests.shipping.base import (
    ALBORZ,
    FARS,
    KARAJ,
    SHIRAZ,
    SHIRAZ_ARABIC,
    make_rate,
)

CREATED = "pricing.shipping_rate_created"
UPDATED = "pricing.shipping_rate_updated"


def create(actor=None, **changes):
    values = {"actor": actor or make_user(), "amount_rial": 100000}
    values.update(changes)
    return services.create_shipping_rate(**values)


def no_duplicate_found():
    """Pretend the pre-check saw nothing, so the database must decide."""
    return mock.patch.object(
        services, "_active_duplicate_exists", return_value=False
    )


class CreateShippingRateTests(TestCase):
    def test_creates_a_rate_with_the_actor(self):
        actor = make_user()
        rate = create(actor, destination_province=ALBORZ)
        self.assertEqual(rate.created_by, actor)
        self.assertEqual(rate.amount_rial, 100000)
        self.assertTrue(rate.is_active)
        self.assertEqual(rate.destination_province, ALBORZ)
        self.assertEqual(rate.origin_province, "")

    def test_places_are_normalized(self):
        rate = create(
            origin_province=" " + FARS + " ",
            origin_city=SHIRAZ_ARABIC,
        )
        self.assertEqual(rate.origin_province, FARS)
        self.assertEqual(rate.origin_city, SHIRAZ)

    def test_writes_an_audit_event(self):
        actor = make_user()
        rate = create(actor, destination_province=ALBORZ)
        log = AuditLog.objects.get(action=CREATED)
        self.assertEqual(log.actor, actor)
        self.assertEqual(log.target_id, str(rate.pk))
        self.assertEqual(log.metadata["amount_rial"], 100000)

    def test_zero_amount_is_allowed(self):
        self.assertEqual(create(amount_rial=0).amount_rial, 0)

    def test_amount_limit_is_allowed(self):
        rate = create(amount_rial=services.AMOUNT_LIMIT)
        self.assertEqual(rate.amount_rial, services.AMOUNT_LIMIT)

    def test_bad_amounts_are_rejected(self):
        bad = [-1, services.AMOUNT_LIMIT + 1, True, "100", 1.5, None]
        for value in bad:
            with self.subTest(value=value):
                with self.assertRaises(PricingValidationError):
                    create(amount_rial=value)
        self.assertEqual(ShippingRate.objects.count(), 0)

    def test_origin_city_without_province_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            create(origin_city=SHIRAZ)

    def test_destination_city_without_province_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            create(destination_city=KARAJ)

    def test_place_must_be_text(self):
        with self.assertRaises(PricingValidationError):
            create(origin_province=5)

    def test_too_long_place_is_rejected(self):
        too_long = "x" * (services.PLACE_MAX_LENGTH + 1)
        with self.assertRaises(PricingValidationError):
            create(destination_province=too_long)

    def test_active_duplicate_is_rejected(self):
        create(destination_province=ALBORZ)
        with self.assertRaises(PricingValidationError):
            create(destination_province=ALBORZ)
        self.assertEqual(ShippingRate.objects.count(), 1)

    def test_duplicate_is_found_after_normalizing(self):
        create(destination_province=FARS, destination_city=SHIRAZ)
        with self.assertRaises(PricingValidationError):
            create(
                destination_province=FARS,
                destination_city=SHIRAZ_ARABIC,
            )

    def test_inactive_duplicate_is_allowed(self):
        create(destination_province=ALBORZ)
        second = create(destination_province=ALBORZ, is_active=False)
        self.assertFalse(second.is_active)

    def test_is_active_must_be_a_bool(self):
        with self.assertRaises(PricingValidationError):
            create(is_active="yes")

    def test_database_conflict_becomes_a_400_error(self):
        create(destination_province=ALBORZ)
        with no_duplicate_found():
            with self.assertRaises(PricingValidationError):
                create(destination_province=ALBORZ)
        self.assertEqual(ShippingRate.objects.count(), 1)


class UpdateShippingRateTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        self.rate = make_rate(100000, destination_province=ALBORZ)

    def update(self, rate=None, **changes):
        return services.update_shipping_rate(
            actor=self.actor, rate=rate or self.rate, **changes
        )

    def test_changes_the_amount(self):
        self.update(amount_rial=250000)
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.amount_rial, 250000)

    def test_writes_the_change_to_the_audit_log(self):
        self.update(amount_rial=250000)
        log = AuditLog.objects.get(action=UPDATED)
        self.assertEqual(log.target_id, str(self.rate.pk))
        self.assertEqual(
            log.metadata["changes"]["amount_rial"],
            {"from": 100000, "to": 250000},
        )

    def test_same_value_writes_no_audit_event(self):
        self.update(amount_rial=100000)
        self.assertEqual(AuditLog.objects.filter(action=UPDATED).count(), 0)

    def test_empty_changes_do_nothing(self):
        self.update()
        self.assertEqual(AuditLog.objects.filter(action=UPDATED).count(), 0)

    def test_deactivates_a_rate(self):
        self.update(is_active=False)
        self.rate.refresh_from_db()
        self.assertFalse(self.rate.is_active)

    def test_place_fields_cannot_be_changed(self):
        for field in services.LOCATION_FIELDS:
            with self.subTest(field=field):
                with self.assertRaises(PricingValidationError):
                    self.update(**{field: FARS})
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.destination_province, ALBORZ)

    def test_bad_amount_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            self.update(amount_rial=-5)
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.amount_rial, 100000)

    def test_reactivating_next_to_an_active_duplicate_is_rejected(self):
        old = make_rate(100, destination_province=ALBORZ, is_active=False)
        with self.assertRaises(PricingValidationError):
            self.update(rate=old, is_active=True)
        old.refresh_from_db()
        self.assertFalse(old.is_active)

    def test_reactivating_without_a_duplicate_works(self):
        old = make_rate(100, destination_province=FARS, is_active=False)
        self.update(rate=old, is_active=True)
        old.refresh_from_db()
        self.assertTrue(old.is_active)

    def test_database_conflict_on_reactivation_becomes_400(self):
        old = make_rate(100, destination_province=ALBORZ, is_active=False)
        with no_duplicate_found():
            with self.assertRaises(PricingValidationError):
                self.update(rate=old, is_active=True)
        old.refresh_from_db()
        self.assertFalse(old.is_active)