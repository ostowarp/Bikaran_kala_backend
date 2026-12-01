from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store
from apps.stores.models import Store, StorePrintSettings
from apps.stores.print_settings.rules import default_config


class StorePrintSettingsModelTests(TestCase):
    def setUp(self):
        _, self.store = make_store()

    def test_no_row_exists_until_first_save(self):
        self.assertEqual(StorePrintSettings.objects.count(), 0)
        with self.assertRaises(StorePrintSettings.DoesNotExist):
            self.store.print_settings

    def test_config_defaults_to_empty_dict(self):
        row = StorePrintSettings.objects.create(store=self.store)
        row.refresh_from_db()
        self.assertEqual(row.config, {})

    def test_config_round_trips_json(self):
        config = default_config()
        config["invoice"]["title"] = "فاکتور فروش ویژه"
        config["invoice"]["copies"] = ["seller", "buyer"]
        config["receipt"]["show_cashier_name"] = False
        row = StorePrintSettings.objects.create(store=self.store, config=config)
        row.refresh_from_db()
        self.assertEqual(row.config, config)

    def test_store_reaches_settings_by_related_name(self):
        row = StorePrintSettings.objects.create(store=self.store)
        store = Store.objects.get(pk=self.store.pk)
        self.assertEqual(store.print_settings.pk, row.pk)

    def test_second_row_for_same_store_is_rejected(self):
        StorePrintSettings.objects.create(store=self.store)
        with self.assertRaises(IntegrityError), transaction.atomic():
            StorePrintSettings.objects.create(store=self.store)

    def test_two_stores_have_separate_rows(self):
        _, other = make_store()
        first = StorePrintSettings.objects.create(
            store=self.store, config={"invoice": {"title": "اول"}}
        )
        second = StorePrintSettings.objects.create(
            store=other, config={"invoice": {"title": "دوم"}}
        )
        first.refresh_from_db()
        second.refresh_from_db()
        self.assertEqual(first.config["invoice"]["title"], "اول")
        self.assertEqual(second.config["invoice"]["title"], "دوم")

    def test_deleting_store_deletes_settings(self):
        StorePrintSettings.objects.create(store=self.store)
        self.store.delete()
        self.assertEqual(StorePrintSettings.objects.count(), 0)

    def test_str_uses_store_id(self):
        row = StorePrintSettings.objects.create(store=self.store)
        self.assertEqual(str(row), f"تنظیمات چاپ فروشگاه {self.store.pk}")