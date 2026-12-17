
"""Database rules of PlatformShippingSettings."""

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.pricing.models import PlatformShippingSettings


class SettingsConstraintTests(TestCase):
    def create(self, **values):
        values.setdefault("id", 1)
        with transaction.atomic():
            return PlatformShippingSettings.objects.create(**values)

    def test_empty_row_is_allowed(self):
        row = self.create()
        self.assertIsNone(row.default_amount_rial)
        self.assertIsNone(row.free_threshold_rial)

    def test_zero_default_amount_is_allowed(self):
        self.assertEqual(self.create(default_amount_rial=0).pk, 1)

    def test_negative_default_amount_is_rejected(self):
        with self.assertRaises(IntegrityError):
            self.create(default_amount_rial=-1)

    def test_threshold_of_one_is_allowed(self):
        self.assertEqual(self.create(free_threshold_rial=1).pk, 1)

    def test_zero_threshold_is_rejected(self):
        with self.assertRaises(IntegrityError):
            self.create(free_threshold_rial=0)

    def test_only_row_one_is_allowed(self):
        with self.assertRaises(IntegrityError):
            self.create(id=2)

    def test_second_row_with_same_id_is_rejected(self):
        self.create()
        with self.assertRaises(IntegrityError):
            self.create()