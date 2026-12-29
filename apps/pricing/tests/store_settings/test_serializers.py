from django.test import TestCase

from apps.access.factories import make_store
from apps.pricing.factories import make_tax_class
from apps.pricing.models import StorePricingSettings
from apps.pricing.store_settings.selectors import get_pricing_settings
from apps.pricing.store_settings.serializers import (
    PricingSettingsSerializer,
    PricingSettingsUpdateSerializer,
)


class PricingSettingsSerializerTests(TestCase):
    def setUp(self):
        _owner, self.store = make_store()

    def test_default_values_when_no_row_exists(self):
        data = PricingSettingsSerializer(get_pricing_settings(self.store)).data
        self.assertEqual(
            dict(data),
            {
                "reprice_enabled": True,
                "reprice_interval_days": 7,
                "rounding_unit": 1000,
                "prices_include_tax": False,
                "default_tax_class": None,
                "free_shipping_threshold_rial": None,
            },
        )

    def test_default_tax_class_is_returned_as_id(self):
        tax_class = make_tax_class(store=self.store)
        row = StorePricingSettings.objects.create(
            store=self.store, default_tax_class=tax_class
        )
        data = PricingSettingsSerializer(row).data
        self.assertEqual(data["default_tax_class"], tax_class.pk)

    def test_output_fields_are_all_read_only(self):
        serializer = PricingSettingsSerializer()
        self.assertTrue(all(f.read_only for f in serializer.fields.values()))


class PricingSettingsUpdateSerializerTests(TestCase):
    def _validated(self, payload):
        serializer = PricingSettingsUpdateSerializer(data=payload)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        return serializer.validated_data

    def _errors(self, payload):
        serializer = PricingSettingsUpdateSerializer(data=payload)
        self.assertFalse(serializer.is_valid())
        return serializer.errors

    def test_all_fields_are_accepted(self):
        payload = {
            "reprice_enabled": False,
            "reprice_interval_days": 14,
            "rounding_unit": 500,
            "prices_include_tax": True,
            "default_tax_class": 5,
        }
        self.assertEqual(dict(self._validated(payload)), payload)

    def test_partial_update_keeps_only_sent_fields(self):
        validated = self._validated({"rounding_unit": 500})
        self.assertEqual(dict(validated), {"rounding_unit": 500})

    def test_default_tax_class_can_be_null(self):
        validated = self._validated({"default_tax_class": None})
        self.assertEqual(dict(validated), {"default_tax_class": None})

    def test_empty_body_is_rejected(self):
        self.assertTrue(self._errors({}))

    def test_unknown_field_store_is_rejected(self):
        self.assertIn("store", self._errors({"store": 1}))

    def test_unknown_field_next_to_valid_field_is_rejected(self):
        errors = self._errors({"rounding_unit": 500, "typo": 1})
        self.assertIn("typo", errors)

    def test_wrong_types_are_rejected(self):
        cases = {
            "reprice_enabled": "maybe",
            "prices_include_tax": "maybe",
            "reprice_interval_days": "abc",
            "rounding_unit": "abc",
            "default_tax_class": "abc",
        }
        for field, value in cases.items():
            with self.subTest(field=field):
                self.assertIn(field, self._errors({field: value}))

    def test_non_dict_body_is_rejected(self):
        serializer = PricingSettingsUpdateSerializer(data=[1, 2])
        self.assertFalse(serializer.is_valid())