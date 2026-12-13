"""Tests of the write operations of the platform identity and print config."""
from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.invoices import rules
from apps.invoices.models import PlatformProfile
from apps.invoices.platform import services


class UpdateProfileTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def update(self, **data):
        return services.update_platform_profile(actor=self.user, data=data)

    def test_creates_the_row_and_returns_trimmed_values(self):
        result = self.update(name="  Acme  ", phone="021")
        self.assertEqual(result["name"], "Acme")
        self.assertEqual(result["phone"], "021")
        self.assertEqual(result["address"], "")
        row = PlatformProfile.objects.get()
        self.assertEqual(row.pk, 1)
        self.assertEqual(row.name, "Acme")

    def test_keys_that_are_not_written_become_empty(self):
        self.update(name="A", address="Addr", economic_code="E1")
        result = self.update(name="B")
        self.assertEqual(result["name"], "B")
        self.assertEqual(result["address"], "")
        self.assertEqual(result["economic_code"], "")
        self.assertEqual(PlatformProfile.objects.count(), 1)

    def test_print_config_is_not_touched(self):
        config = {"invoice": {"title": "T"}}
        PlatformProfile.objects.create(name="A", print_config=config)
        self.update(name="B")
        self.assertEqual(PlatformProfile.objects.get().print_config, config)

    def test_empty_name_is_rejected_without_row_or_log(self):
        with self.assertRaises(ValidationError) as ctx:
            self.update(name="   ")
        self.assertIn("profile", ctx.exception.detail)
        self.assertEqual(PlatformProfile.objects.count(), 0)
        self.assertFalse(
            AuditLog.objects.filter(action=services.PROFILE_UPDATED).exists()
        )

    def test_too_long_value_is_rejected(self):
        too_long = "x" * (rules.MAX_ADDRESS_LENGTH + 1)
        with self.assertRaises(ValidationError) as ctx:
            self.update(name="A", address=too_long)
        self.assertIn("profile", ctx.exception.detail)
        self.assertEqual(PlatformProfile.objects.count(), 0)

    def test_log_has_no_store_and_no_field_text(self):
        self.update(name="Acme", address="Secret street")
        log = AuditLog.objects.get(action=services.PROFILE_UPDATED)
        self.assertEqual(log.actor, self.user)
        self.assertIsNone(log.store_id)
        self.assertEqual(log.target_type, PlatformProfile._meta.label_lower)
        self.assertEqual(log.target_id, "1")
        self.assertNotIn("Acme", str(log.metadata))
        self.assertNotIn("Secret", str(log.metadata))


class UpdatePrintConfigTests(TestCase):
    def setUp(self):
        self.user = make_user()

    def update(self, config):
        return services.update_platform_print_config(
            actor=self.user, config=config
        )

    def test_without_row_creates_one_with_an_empty_name(self):
        self.update({"invoice": {"title": "T"}})
        row = PlatformProfile.objects.get()
        self.assertEqual(row.pk, 1)
        self.assertEqual(row.name, "")
        self.assertEqual(row.print_config["invoice"]["title"], "T")

    def test_returns_the_complete_config(self):
        result = self.update({"invoice": {"title": "T", "show_tax": False}})
        default = rules.default_platform_config()
        self.assertEqual(set(result["invoice"]), set(default["invoice"]))
        self.assertEqual(result["invoice"]["title"], "T")
        self.assertFalse(result["invoice"]["show_tax"])
        self.assertEqual(
            result["invoice"]["paper_size"], default["invoice"]["paper_size"]
        )

    def test_second_save_replaces_everything(self):
        self.update({"invoice": {"title": "A", "show_tax": False}})
        result = self.update({"invoice": {"show_logo": False}})
        default = rules.default_platform_config()
        self.assertEqual(
            result["invoice"]["title"], default["invoice"]["title"]
        )
        self.assertTrue(result["invoice"]["show_tax"])
        self.assertFalse(result["invoice"]["show_logo"])
        self.assertEqual(PlatformProfile.objects.get().print_config, result)

    def test_empty_config_gives_the_defaults(self):
        result = self.update({})
        self.assertEqual(result, rules.default_platform_config())

    def test_identity_is_not_touched(self):
        PlatformProfile.objects.create(name="Acme", phone="021")
        self.update({"invoice": {"title": "T"}})
        row = PlatformProfile.objects.get()
        self.assertEqual(row.name, "Acme")
        self.assertEqual(row.phone, "021")

    def test_too_big_config_is_rejected_without_row_or_log(self):
        big = "x" * (rules.MAX_CONFIG_BYTES + 1)
        with self.assertRaises(ValidationError) as ctx:
            self.update({"invoice": {"footer_text": big}})
        self.assertIn("config", ctx.exception.detail)
        self.assertEqual(PlatformProfile.objects.count(), 0)
        self.assertFalse(
            AuditLog.objects.filter(
                action=services.PRINT_SETTINGS_UPDATED
            ).exists()
        )

    def test_unknown_key_is_rejected(self):
        with self.assertRaises(ValidationError) as ctx:
            self.update({"invoice": {"show_stamp": True}})
        self.assertIn("config", ctx.exception.detail)
        self.assertEqual(PlatformProfile.objects.count(), 0)

    def test_log_has_no_store_and_no_field_text(self):
        self.update({"invoice": {"title": "Secret title"}})
        log = AuditLog.objects.get(action=services.PRINT_SETTINGS_UPDATED)
        self.assertEqual(log.actor, self.user)
        self.assertIsNone(log.store_id)
        self.assertEqual(log.target_type, PlatformProfile._meta.label_lower)
        self.assertEqual(log.target_id, "1")
        self.assertNotIn("Secret", str(log.metadata))