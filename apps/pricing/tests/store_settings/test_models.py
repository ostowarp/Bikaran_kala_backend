from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store
from apps.pricing.factories import make_tax_class
from apps.pricing.models import StorePricingSettings


class StorePricingSettingsModelTests(TestCase):
    def test_default_values(self):
        _owner, store = make_store()
        settings = StorePricingSettings.objects.create(store=store)

        self.assertTrue(settings.reprice_enabled)
        self.assertEqual(settings.reprice_interval_days, 7)
        self.assertEqual(settings.rounding_unit, 1000)
        self.assertFalse(settings.prices_include_tax)
        self.assertIsNone(settings.default_tax_class)

    def test_only_one_settings_row_per_store(self):
        _owner, store = make_store()
        StorePricingSettings.objects.create(store=store)

        with self.assertRaises(IntegrityError), transaction.atomic():
            StorePricingSettings.objects.create(store=store)

    def test_reprice_interval_must_be_at_least_one_day(self):
        _owner, store = make_store()

        with self.assertRaises(IntegrityError), transaction.atomic():
            StorePricingSettings.objects.create(
                store=store,
                reprice_interval_days=0,
            )

    def test_rounding_unit_must_be_positive(self):
        _owner, store = make_store()

        with self.assertRaises(IntegrityError), transaction.atomic():
            StorePricingSettings.objects.create(
                store=store,
                rounding_unit=0,
            )

    def test_default_tax_class_can_be_set(self):
        _owner, store = make_store()
        tax_class = make_tax_class(store=store)

        settings = StorePricingSettings.objects.create(
            store=store,
            default_tax_class=tax_class,
        )

        self.assertEqual(settings.default_tax_class, tax_class)