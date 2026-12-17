"""API tests of the platform shipping settings."""

from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import client_for, make_staff
from apps.core.models import AuditLog
from apps.pricing.models import PlatformShippingSettings
from apps.pricing.shipping.services import AMOUNT_LIMIT
from apps.pricing.shipping.settings_services import SETTINGS_UPDATED

VIEW = "platform.settings.setting.view"
MANAGE = "platform.settings.shipping.manage"
EMPTY = {"default_amount_rial": None, "free_threshold_rial": None}
GOOD = {"default_amount_rial": 180000, "free_threshold_rial": 4000000}


def body(default, threshold):
    return {
        "default_amount_rial": default,
        "free_threshold_rial": threshold,
    }


class SettingsApiBase(TestCase):
    def setUp(self):
        self.writer_user = make_staff([MANAGE])
        self.writer = client_for(self.writer_user)
        self.reader = client_for(make_staff([VIEW]))
        self.nobody = client_for(make_staff([]))
        self.url = reverse("shipping-settings")

    def put(self, data, client=None):
        return (client or self.writer).put(self.url, data, format="json")


class SettingsAccessTests(SettingsApiBase):
    def test_anonymous_get_is_rejected(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_anonymous_put_is_rejected(self):
        response = APIClient().put(self.url, GOOD, format="json")
        self.assertIn(response.status_code, (401, 403))

    def test_get_requires_view_permission(self):
        self.assertEqual(self.nobody.get(self.url).status_code, 403)

    def test_manage_permission_includes_view(self):
        self.assertEqual(self.writer.get(self.url).status_code, 200)

    def test_reader_cannot_put(self):
        response = self.put(GOOD, self.reader)
        self.assertEqual(response.status_code, 403)

    def test_member_without_permission_cannot_put(self):
        response = self.put(GOOD, self.nobody)
        self.assertEqual(response.status_code, 403)


class SettingsReadTests(SettingsApiBase):
    def test_get_without_row_gives_empty_values(self):
        response = self.reader.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, EMPTY)
        self.assertFalse(PlatformShippingSettings.objects.exists())

    def test_get_gives_saved_values(self):
        self.put(GOOD)
        response = self.reader.get(self.url)
        self.assertEqual(response.data, GOOD)


class SettingsPutTests(SettingsApiBase):
    def test_put_saves_and_returns_the_values(self):
        response = self.put(GOOD)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, GOOD)

    def test_put_is_stored_in_the_database(self):
        self.put(GOOD)
        row = PlatformShippingSettings.objects.get()
        self.assertEqual(row.default_amount_rial, 180000)
        self.assertEqual(row.free_threshold_rial, 4000000)

    def test_put_null_clears_the_values(self):
        self.put(GOOD)
        response = self.put(body(None, None))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, EMPTY)

    def test_put_writes_one_audit_log_with_the_actor(self):
        self.put(GOOD)
        entry = AuditLog.objects.get(action=SETTINGS_UPDATED)
        self.assertEqual(entry.actor_id, self.writer_user.pk)

    def test_put_with_a_missing_field_is_rejected(self):
        response = self.put({"default_amount_rial": 5})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.put({}).status_code, 400)

    def test_put_with_an_unknown_field_is_rejected(self):
        data = dict(GOOD, extra=1)
        self.assertEqual(self.put(data).status_code, 400)

    def test_bad_values_are_rejected(self):
        bad_bodies = [
            body(-1, None),
            body("abc", None),
            body(AMOUNT_LIMIT + 1, None),
            body(None, 0),
            body(None, -5),
            body(None, "abc"),
            body(None, AMOUNT_LIMIT + 1),
        ]
        for data in bad_bodies:
            with self.subTest(data=data):
                self.assertEqual(self.put(data).status_code, 400)

    def test_rejected_put_keeps_the_old_values(self):
        self.put(GOOD)
        self.assertEqual(self.put(body(5, 0)).status_code, 400)
        self.assertEqual(self.reader.get(self.url).data, GOOD)


class SettingsMethodTests(SettingsApiBase):
    def test_patch_is_not_allowed(self):
        response = self.writer.patch(self.url, GOOD, format="json")
        self.assertEqual(response.status_code, 405)

    def test_post_is_not_allowed(self):
        response = self.writer.post(self.url, GOOD, format="json")
        self.assertEqual(response.status_code, 405)

    def test_delete_is_not_allowed(self):
        self.assertEqual(self.writer.delete(self.url).status_code, 405)

    def test_multipart_put_is_not_supported(self):
        response = self.writer.put(self.url, GOOD, format="multipart")
        self.assertEqual(response.status_code, 415)