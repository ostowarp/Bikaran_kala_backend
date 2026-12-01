from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.stores.models import StorePrintSettings
from apps.stores.print_settings import rules, services


def oversize_config():
    config = rules.default_config()
    config["invoice"]["footer_text"] = "ی" * 30000
    return config


class UpdatePrintSettingsTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def save(self, config, store=None):
        return services.update_print_settings(
            actor=self.owner, store=store or self.store, config=config
        )

    def test_first_save_creates_a_row(self):
        self.save({"invoice": {"title": "فاکتور من"}})
        self.assertEqual(StorePrintSettings.objects.count(), 1)

    def test_returns_full_config(self):
        result = self.save({"invoice": {"title": "فاکتور من"}})
        self.assertEqual(set(result), {"invoice", "receipt"})
        self.assertEqual(
            set(result["invoice"]), set(rules.default_config()["invoice"])
        )

    def test_partial_config_is_filled_with_defaults(self):
        result = self.save({"invoice": {"title": "فاکتور من"}})
        defaults = rules.default_config()
        self.assertEqual(result["invoice"]["title"], "فاکتور من")
        self.assertEqual(result["receipt"], defaults["receipt"])

    def test_empty_dict_resets_to_defaults(self):
        self.save({"invoice": {"title": "فاکتور من"}})
        self.save({})
        row = StorePrintSettings.objects.get(store=self.store)
        self.assertEqual(row.config, rules.default_config())

    def test_second_save_updates_the_same_row(self):
        self.save({"invoice": {"title": "اول"}})
        self.save({"invoice": {"title": "دوم"}})
        self.assertEqual(StorePrintSettings.objects.count(), 1)
        row = StorePrintSettings.objects.get(store=self.store)
        self.assertEqual(row.config["invoice"]["title"], "دوم")

    def test_omitted_key_goes_back_to_default(self):
        self.save({"invoice": {"title": "اول", "show_logo": False}})
        self.save({"invoice": {"title": "دوم"}})
        row = StorePrintSettings.objects.get(store=self.store)
        self.assertIs(
            row.config["invoice"]["show_logo"],
            rules.default_config()["invoice"]["show_logo"],
        )

    def test_oversize_config_is_rejected_and_nothing_is_saved(self):
        with self.assertRaises(ValidationError):
            self.save(oversize_config())
        self.assertEqual(StorePrintSettings.objects.count(), 0)

    def test_oversize_update_keeps_old_config(self):
        self.save({"invoice": {"title": "قدیمی"}})
        with self.assertRaises(ValidationError):
            self.save(oversize_config())
        row = StorePrintSettings.objects.get(store=self.store)
        self.assertEqual(row.config["invoice"]["title"], "قدیمی")

    def test_worst_case_texts_are_accepted(self):
        config = rules.default_config()
        for section in config:
            config[section]["title"] = "ی" * rules.TITLE_MAX_LENGTH
            config[section]["footer_text"] = "ی" * rules.FOOTER_MAX_LENGTH
        self.save(config)
        self.assertEqual(StorePrintSettings.objects.count(), 1)

    def test_input_is_not_changed(self):
        data = {"invoice": {"copies": ["seller"]}}
        self.save(data)
        self.assertEqual(data, {"invoice": {"copies": ["seller"]}})

    def test_other_store_is_untouched(self):
        _, other = make_store()
        self.save({"invoice": {"title": "دیگری"}}, store=other)
        self.save({"invoice": {"title": "من"}})
        other_row = StorePrintSettings.objects.get(store=other)
        self.assertEqual(other_row.config["invoice"]["title"], "دیگری")

    def test_stored_config_equals_returned_config(self):
        result = self.save({"receipt": {"show_cashier_name": False}})
        row = StorePrintSettings.objects.get(store=self.store)
        self.assertEqual(row.config, result)