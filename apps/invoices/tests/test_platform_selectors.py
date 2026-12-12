"""Tests of the read operations of the platform identity and print config."""
from django.test import TestCase

from apps.invoices import rules
from apps.invoices.models import PlatformProfile
from apps.invoices.platform import selectors


class PlatformProfileSelectorTests(TestCase):
    def test_without_row_every_field_is_empty(self):
        result = selectors.get_platform_profile()
        self.assertEqual(set(result), set(selectors.PROFILE_FIELDS))
        self.assertEqual(set(result.values()), {""})
        self.assertEqual(PlatformProfile.objects.count(), 0)

    def test_with_row_returns_the_five_fields_only(self):
        PlatformProfile.objects.create(
            name="Acme",
            address="Addr",
            phone="021",
            postal_code="1234567890",
            economic_code="E1",
        )
        self.assertEqual(
            selectors.get_platform_profile(),
            {
                "name": "Acme",
                "address": "Addr",
                "phone": "021",
                "postal_code": "1234567890",
                "economic_code": "E1",
            },
        )


class PlatformPrintConfigSelectorTests(TestCase):
    def test_without_row_returns_defaults_and_creates_nothing(self):
        result = selectors.get_platform_print_config()
        self.assertEqual(result, rules.default_platform_config())
        self.assertEqual(PlatformProfile.objects.count(), 0)

    def test_missing_keys_take_default_values(self):
        PlatformProfile.objects.create(
            name="", print_config={"invoice": {"title": "T"}}
        )
        result = selectors.get_platform_print_config()
        self.assertEqual(result["invoice"]["title"], "T")
        self.assertTrue(result["invoice"]["show_tax"])
        self.assertEqual(result["invoice"]["copies"], ["buyer"])

    def test_row_with_empty_config_returns_defaults(self):
        PlatformProfile.objects.create(name="Acme", print_config={})
        self.assertEqual(
            selectors.get_platform_print_config(),
            rules.default_platform_config(),
        )

    def test_changing_the_result_does_not_change_the_defaults(self):
        result = selectors.get_platform_print_config()
        result["invoice"]["title"] = "changed"
        again = selectors.get_platform_print_config()
        self.assertNotEqual(again["invoice"]["title"], "changed")