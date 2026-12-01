from django.test import TestCase

from apps.access.factories import make_store
from apps.stores.models import StorePrintSettings
from apps.stores.print_settings import rules, selectors


class GetPrintSettingsTests(TestCase):
    def setUp(self):
        _, self.store = make_store()

    def test_no_row_gives_defaults(self):
        self.assertEqual(
            selectors.get_print_settings(self.store), rules.default_config()
        )

    def test_does_not_create_a_row(self):
        selectors.get_print_settings(self.store)
        self.assertEqual(StorePrintSettings.objects.count(), 0)

    def test_partial_stored_config_is_filled_with_defaults(self):
        StorePrintSettings.objects.create(
            store=self.store, config={"invoice": {"title": "فاکتور من"}}
        )
        result = selectors.get_print_settings(self.store)
        defaults = rules.default_config()
        self.assertEqual(result["invoice"]["title"], "فاکتور من")
        self.assertEqual(
            result["invoice"]["paper_size"], defaults["invoice"]["paper_size"]
        )
        self.assertEqual(result["receipt"], defaults["receipt"])

    def test_key_missing_from_old_row_gets_default(self):
        old = rules.default_config()
        del old["invoice"]["show_qr_code"]
        StorePrintSettings.objects.create(store=self.store, config=old)
        result = selectors.get_print_settings(self.store)
        self.assertIn("show_qr_code", result["invoice"])

    def test_other_store_settings_do_not_leak(self):
        _, other = make_store()
        StorePrintSettings.objects.create(
            store=other, config={"invoice": {"title": "دیگری"}}
        )
        self.assertEqual(
            selectors.get_print_settings(self.store), rules.default_config()
        )

    def test_result_is_independent_copy(self):
        first = selectors.get_print_settings(self.store)
        first["invoice"]["copies"].append("seller")
        second = selectors.get_print_settings(self.store)
        self.assertEqual(second["invoice"]["copies"], ["buyer"])