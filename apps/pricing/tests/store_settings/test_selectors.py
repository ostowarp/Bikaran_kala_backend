from django.test import TestCase

from apps.access.factories import make_store
from apps.pricing.models import StorePricingSettings
from apps.pricing.store_settings.selectors import get_pricing_settings


class GetPricingSettingsTests(TestCase):
    def test_returns_saved_settings(self):
        _owner, store = make_store()
        saved = StorePricingSettings.objects.create(
            store=store, reprice_interval_days=14
        )
        result = get_pricing_settings(store)
        self.assertEqual(result.pk, saved.pk)
        self.assertEqual(result.reprice_interval_days, 14)

    def test_returns_unsaved_defaults_without_writing(self):
        _owner, store = make_store()
        result = get_pricing_settings(store)
        self.assertIsNone(result.pk)
        self.assertTrue(result.reprice_enabled)
        self.assertEqual(result.reprice_interval_days, 7)
        self.assertEqual(result.rounding_unit, 1000)
        self.assertFalse(result.prices_include_tax)
        self.assertIsNone(result.default_tax_class)
        self.assertFalse(StorePricingSettings.objects.exists())

    def test_each_store_gets_its_own_settings(self):
        _owner_1, store_1 = make_store()
        _owner_2, store_2 = make_store()
        StorePricingSettings.objects.create(store=store_1, rounding_unit=500)
        self.assertEqual(get_pricing_settings(store_1).rounding_unit, 500)
        self.assertEqual(get_pricing_settings(store_2).rounding_unit, 1000)