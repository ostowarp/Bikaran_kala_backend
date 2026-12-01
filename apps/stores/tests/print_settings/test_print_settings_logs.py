from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.stores.print_settings import rules, services

TITLE = "عنوان آزمایشی"
FOOTER = "متن پایانی آزمایشی"


def logs():
    return AuditLog.objects.filter(
        action=services.PRINT_SETTINGS_UPDATED
    ).order_by("id")


def oversize_config():
    config = rules.default_config()
    config["invoice"]["footer_text"] = "ی" * 30000
    return config


class PrintSettingsLogTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def save(self, config):
        return services.update_print_settings(
            actor=self.owner, store=self.store, config=config
        )

    def test_save_writes_one_log(self):
        self.save({"invoice": {"title": TITLE}})
        self.assertEqual(logs().count(), 1)

    def test_log_actor_is_the_saver(self):
        self.save({"invoice": {"title": TITLE}})
        self.assertEqual(logs().first().actor, self.owner)

    def test_log_points_to_the_store(self):
        self.save({"invoice": {"title": TITLE}})
        entry = logs().first()
        self.assertEqual(entry.target_type, "stores.store")
        self.assertEqual(entry.target_id, str(self.store.pk))
        self.assertEqual(entry.store_id, self.store.pk)

    def test_log_metadata_has_no_texts(self):
        self.save({"invoice": {"title": TITLE, "footer_text": FOOTER}})
        entry = logs().first()
        self.assertEqual(entry.metadata, {})
        text = str(entry.metadata)
        self.assertNotIn(TITLE, text)
        self.assertNotIn(FOOTER, text)

    def test_each_save_writes_one_log(self):
        self.save({"invoice": {"title": TITLE}})
        self.save({"invoice": {"title": "عنوان دوم"}})
        self.assertEqual(logs().count(), 2)

    def test_failed_save_writes_no_log(self):
        with self.assertRaises(ValidationError):
            self.save(oversize_config())
        self.assertEqual(logs().count(), 0)