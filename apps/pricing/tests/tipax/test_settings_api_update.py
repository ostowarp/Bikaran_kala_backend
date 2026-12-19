"""Saving and reading the Tipax settings through the API."""

from django.utils import timezone

from apps.core.models import AuditLog
from apps.pricing.models import TipaxSettings

from .api_base import (
    NEW_PASSWORD,
    OTHER_URL,
    SETTINGS_KEYS,
    ApiTestBase,
    body_without,
    good_body,
)
from .base import API_URL, PASSWORD, TOKEN_URL, USERNAME

UPDATED = "pricing.tipax_settings_updated"
BAD_URLS = (
    "http://tipax.example.com",
    "https://",
    "tipax.example.com",
    "ftp://tipax.example.com",
    "https://user:pw@tipax.example.com",
    "https://tipax.example.com/?a=1",
    "https://tipax.example.com/#top",
    "https://tipax.example.com/a b",
    "https://tipax.example.com:abc/",
    "https://" + "a" * 300 + ".com",
)


class ReadTests(ApiTestBase):
    def test_empty_before_the_first_save(self):
        response = self.admin.get(self.settings_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "token_url": "",
                "api_base_url": "",
                "username": "",
                "has_password": False,
                "synced_base_url": "",
                "synced_at": None,
                "cache_is_current": False,
            },
        )
        self.assertEqual(TipaxSettings.objects.count(), 0)

    def test_password_is_never_returned(self):
        saved = self.put_settings()
        read = self.admin.get(self.settings_url)
        for response in (saved, read):
            self.assertEqual(set(response.json()), SETTINGS_KEYS)
            self.assertNotIn(PASSWORD.encode(), response.content)


class SaveTests(ApiTestBase):
    def row(self):
        return TipaxSettings.objects.get(pk=1)

    def test_first_save(self):
        response = self.put_settings()
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["token_url"], TOKEN_URL)
        self.assertEqual(data["api_base_url"], API_URL)
        self.assertEqual(data["username"], USERNAME)
        self.assertTrue(data["has_password"])
        self.assertEqual(self.row().password, PASSWORD)

    def test_unknown_key_is_refused(self):
        response = self.put_settings(good_body(extra="x"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(TipaxSettings.objects.count(), 0)

    def test_missing_key_is_refused(self):
        response = self.put_settings(body_without("username"))
        self.assertEqual(response.status_code, 400)

    def test_null_is_refused(self):
        response = self.put_settings(good_body(username=None))
        self.assertEqual(response.status_code, 400)


class PasswordTests(ApiTestBase):
    def setUp(self):
        super().setUp()
        self.put_settings()

    def row(self):
        return TipaxSettings.objects.get(pk=1)

    def test_password_stays_when_nothing_changes(self):
        response = self.put_settings(body_without("password"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.row().password, PASSWORD)

    def test_new_password_replaces_the_old(self):
        body = good_body(password=NEW_PASSWORD)
        self.assertEqual(self.put_settings(body).status_code, 200)
        self.assertEqual(self.row().password, NEW_PASSWORD)

    def test_blank_password_clears_it(self):
        response = self.put_settings(good_body(password=""))
        self.assertFalse(response.json()["has_password"])
        self.assertEqual(self.row().password, "")

    def test_changed_value_needs_the_password(self):
        changes = (
            ("token_url", OTHER_URL),
            ("api_base_url", OTHER_URL),
            ("username", "other-user"),
        )
        for name, value in changes:
            with self.subTest(name=name):
                body = body_without("password", **{name: value})
                self.assertEqual(self.put_settings(body).status_code, 400)
                saved = getattr(self.row(), name)
                self.assertEqual(saved, good_body()[name])

    def test_changed_value_with_password_is_saved(self):
        body = good_body(api_base_url=OTHER_URL)
        self.assertEqual(self.put_settings(body).status_code, 200)
        self.assertEqual(self.row().api_base_url, OTHER_URL)

    def test_clearing_a_value_needs_no_password(self):
        body = body_without("password", api_base_url="")
        self.assertEqual(self.put_settings(body).status_code, 200)
        self.assertEqual(self.row().api_base_url, "")
        self.assertEqual(self.row().password, PASSWORD)

    def test_filling_it_again_needs_the_password(self):
        self.put_settings(body_without("password", api_base_url=""))
        again = body_without("password")
        self.assertEqual(self.put_settings(again).status_code, 400)
        self.assertEqual(self.row().api_base_url, "")

    def test_first_save_without_password_is_refused(self):
        TipaxSettings.objects.all().delete()
        response = self.put_settings(body_without("password"))
        self.assertEqual(response.status_code, 400)
        self.assertEqual(TipaxSettings.objects.count(), 0)


class UrlRuleTests(ApiTestBase):
    def test_bad_addresses_are_refused(self):
        for name in ("token_url", "api_base_url"):
            for value in BAD_URLS:
                with self.subTest(name=name, value=value[:30]):
                    body = good_body(**{name: value})
                    response = self.put_settings(body)
                    self.assertEqual(response.status_code, 400)
        self.assertEqual(TipaxSettings.objects.count(), 0)

    def test_address_with_a_path_is_fine(self):
        body = good_body(api_base_url="https://tipax.example.com/api/")
        self.assertEqual(self.put_settings(body).status_code, 200)

    def test_blank_addresses_mean_not_configured(self):
        body = good_body(token_url="", api_base_url="", username="")
        response = self.put_settings(body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["api_base_url"], "")


class LogTests(ApiTestBase):
    def logs(self):
        return AuditLog.objects.filter(action=UPDATED)

    def test_first_save_is_logged(self):
        self.put_settings()
        log = self.logs().get()
        self.assertEqual(log.actor_id, self.admin_user.pk)
        self.assertEqual(
            log.metadata,
            {
                "changed_fields": ["token_url", "api_base_url", "username"],
                "secret_changed": True,
            },
        )

    def test_no_secret_or_address_in_the_log(self):
        self.put_settings()
        log = self.logs().get()
        text = str(log.metadata)
        for secret in (PASSWORD, TOKEN_URL, API_URL):
            self.assertNotIn(secret, text)
        for key in log.metadata:
            self.assertNotIn("password", key)
            self.assertNotIn("token", key)

    def test_same_save_twice_logs_once(self):
        self.put_settings()
        self.put_settings()
        self.assertEqual(self.logs().count(), 1)

    def test_password_only_change_is_logged(self):
        self.put_settings()
        self.put_settings(good_body(password=NEW_PASSWORD))
        self.assertEqual(self.logs().count(), 2)
        last = self.logs().order_by("-pk").first()
        self.assertEqual(
            last.metadata,
            {"changed_fields": [], "secret_changed": True},
        )

    def test_secret_flag_is_false_when_password_is_kept(self):
        self.put_settings()
        self.put_settings(body_without("password", username=""))
        last = self.logs().order_by("-pk").first()
        self.assertEqual(
            last.metadata,
            {"changed_fields": ["username"], "secret_changed": False},
        )


class CacheFlagTests(ApiTestBase):
    def mark_synced(self, url):
        TipaxSettings.objects.filter(pk=1).update(
            synced_base_url=url, synced_at=timezone.now()
        )

    def flag(self, response):
        return response.json()["cache_is_current"]

    def test_false_until_the_first_sync(self):
        self.assertFalse(self.flag(self.put_settings()))

    def test_true_after_a_sync_of_the_same_address(self):
        self.put_settings()
        self.mark_synced(API_URL)
        self.assertTrue(self.flag(self.admin.get(self.settings_url)))

    def test_false_when_the_address_changed(self):
        self.put_settings()
        self.mark_synced(API_URL)
        response = self.put_settings(good_body(api_base_url=OTHER_URL))
        self.assertFalse(self.flag(response))

    def test_false_without_a_sync_time(self):
        self.put_settings()
        TipaxSettings.objects.filter(pk=1).update(synced_base_url=API_URL)
        self.assertFalse(self.flag(self.admin.get(self.settings_url)))