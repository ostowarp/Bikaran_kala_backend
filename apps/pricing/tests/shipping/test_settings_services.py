"""Tests of reading and changing the platform shipping settings."""

from django.test import TestCase

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import PlatformShippingSettings
from apps.pricing.shipping.services import AMOUNT_LIMIT
from apps.pricing.shipping.settings_selectors import get_shipping_settings
from apps.pricing.shipping.settings_services import (
    SETTINGS_UPDATED,
    update_shipping_settings,
)

EMPTY = {"default_amount_rial": None, "free_threshold_rial": None}
TARGET = "pricing.platformshippingsettings"


def log_rows():
    return AuditLog.objects.filter(action=SETTINGS_UPDATED)


class SettingsTestBase(TestCase):
    def setUp(self):
        self.actor = make_user()

    def save(self, default=None, threshold=None):
        return update_shipping_settings(
            actor=self.actor,
            default_amount_rial=default,
            free_threshold_rial=threshold,
        )


class ReadSettingsTests(SettingsTestBase):
    def test_no_row_gives_empty_values_and_creates_nothing(self):
        self.assertEqual(get_shipping_settings(), EMPTY)
        self.assertFalse(PlatformShippingSettings.objects.exists())

    def test_saved_values_are_read(self):
        self.save(180000, 4000000)
        self.assertEqual(
            get_shipping_settings(),
            {
                "default_amount_rial": 180000,
                "free_threshold_rial": 4000000,
            },
        )


class UpdateSettingsTests(SettingsTestBase):
    def test_first_save_creates_the_only_row(self):
        self.save(180000, 4000000)
        self.assertEqual(PlatformShippingSettings.objects.count(), 1)
        self.assertEqual(PlatformShippingSettings.objects.get().pk, 1)

    def test_returns_the_new_values(self):
        result = self.save(180000, 4000000)
        self.assertEqual(result["default_amount_rial"], 180000)
        self.assertEqual(result["free_threshold_rial"], 4000000)

    def test_second_save_replaces_the_values(self):
        self.save(180000, 4000000)
        self.save(250000, 5000000)
        self.assertEqual(PlatformShippingSettings.objects.count(), 1)
        self.assertEqual(
            get_shipping_settings(),
            {
                "default_amount_rial": 250000,
                "free_threshold_rial": 5000000,
            },
        )

    def test_none_clears_a_value(self):
        self.save(180000, 4000000)
        self.save(180000, None)
        values = get_shipping_settings()
        self.assertEqual(values["default_amount_rial"], 180000)
        self.assertIsNone(values["free_threshold_rial"])

    def test_limits_are_accepted(self):
        self.assertEqual(self.save(0, 1)["free_threshold_rial"], 1)
        result = self.save(AMOUNT_LIMIT, AMOUNT_LIMIT)
        self.assertEqual(result["default_amount_rial"], AMOUNT_LIMIT)
        self.assertEqual(result["free_threshold_rial"], AMOUNT_LIMIT)


class ValidationTests(SettingsTestBase):
    def test_bad_default_amounts_are_rejected(self):
        for bad in (-1, True, 1.5, "5", AMOUNT_LIMIT + 1):
            with self.subTest(value=bad):
                with self.assertRaises(PricingValidationError):
                    self.save(default=bad)

    def test_bad_thresholds_are_rejected(self):
        for bad in (0, -1, True, 1.5, "5", AMOUNT_LIMIT + 1):
            with self.subTest(value=bad):
                with self.assertRaises(PricingValidationError):
                    self.save(threshold=bad)

    def test_rejected_update_keeps_old_values(self):
        self.save(180000, 4000000)
        with self.assertRaises(PricingValidationError):
            self.save(250000, 0)
        self.assertEqual(
            get_shipping_settings(),
            {
                "default_amount_rial": 180000,
                "free_threshold_rial": 4000000,
            },
        )

    def test_rejected_update_creates_no_row(self):
        with self.assertRaises(PricingValidationError):
            self.save(-1, None)
        self.assertFalse(PlatformShippingSettings.objects.exists())


class LogTests(SettingsTestBase):
    def test_change_is_logged_with_actor_and_target(self):
        self.save(180000, 4000000)
        entry = log_rows().get()
        self.assertEqual(entry.actor_id, self.actor.pk)
        self.assertEqual(entry.target_type, TARGET)
        self.assertEqual(entry.target_id, "1")

    def test_first_save_logs_old_and_new_values(self):
        self.save(180000, 4000000)
        changes = log_rows().get().metadata["changes"]
        self.assertEqual(
            changes,
            {
                "default_amount_rial": {"from": None, "to": 180000},
                "free_threshold_rial": {"from": None, "to": 4000000},
            },
        )

    def test_same_values_are_not_logged_again(self):
        self.save(180000, 4000000)
        self.save(180000, 4000000)
        self.assertEqual(log_rows().count(), 1)

    def test_only_changed_field_is_in_the_log(self):
        self.save(180000, 4000000)
        self.save(250000, 4000000)
        entry = log_rows().order_by("-id").first()
        self.assertEqual(
            entry.metadata,
            {
                "changes": {
                    "default_amount_rial": {
                        "from": 180000,
                        "to": 250000,
                    }
                }
            },
        )

    def test_first_save_of_empty_values_is_not_logged(self):
        self.save(None, None)
        self.assertEqual(log_rows().count(), 0)