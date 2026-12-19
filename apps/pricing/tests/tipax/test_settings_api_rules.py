"""Limits, log target and repeated saves of the Tipax settings API."""

from apps.core.models import AuditLog
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import TipaxSettings
from apps.pricing.shipping.tipax.settings_services import (
    URL_MAX_LENGTH,
    update_tipax_settings,
)

from .api_base import SETTINGS_KEYS, ApiTestBase, body_without, good_body
from .base import API_URL, PASSWORD, TOKEN_URL, USERNAME

NON_ASCII_URLS = (
    "https://tipax.example.com/\u00e9",
    "https://\u00e9.example.com",
    "https://tipax.example.com/\u0633",
)


def url_of_length(length):
    """An https address with exactly this many characters."""
    return "https://" + "a" * (length - 12) + ".com"


class UrlLengthTests(ApiTestBase):
    def save_directly(self, **changes):
        values = {
            "actor": self.admin_user,
            "token_url": TOKEN_URL,
            "api_base_url": API_URL,
            "username": USERNAME,
            "password": PASSWORD,
        }
        values.update(changes)
        return update_tipax_settings(**values)

    def test_helper_builds_the_exact_length(self):
        self.assertEqual(len(url_of_length(URL_MAX_LENGTH)), URL_MAX_LENGTH)

    def test_limit_length_is_accepted_by_the_api(self):
        url = url_of_length(URL_MAX_LENGTH)
        for name in ("token_url", "api_base_url"):
            with self.subTest(name=name):
                response = self.put_settings(good_body(**{name: url}))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()[name], url)

    def test_limit_length_is_accepted_by_the_service(self):
        url = url_of_length(URL_MAX_LENGTH)
        for name in ("token_url", "api_base_url"):
            with self.subTest(name=name):
                result = self.save_directly(**{name: url})
                self.assertEqual(result[name], url)

    def test_one_more_is_refused_by_the_api(self):
        url = url_of_length(URL_MAX_LENGTH + 1)
        for name in ("token_url", "api_base_url"):
            with self.subTest(name=name):
                response = self.put_settings(good_body(**{name: url}))
                self.assertEqual(response.status_code, 400)
        self.assertEqual(TipaxSettings.objects.count(), 0)

    def test_one_more_is_refused_by_the_service(self):
        url = url_of_length(URL_MAX_LENGTH + 1)
        for name in ("token_url", "api_base_url"):
            with self.subTest(name=name):
                with self.assertRaises(PricingValidationError):
                    self.save_directly(**{name: url})
        self.assertEqual(TipaxSettings.objects.count(), 0)


class NonAsciiTests(ApiTestBase):
    def test_non_ascii_addresses_are_refused(self):
        for name in ("token_url", "api_base_url"):
            for value in NON_ASCII_URLS:
                with self.subTest(name=name, value=ascii(value)):
                    response = self.put_settings(
                        good_body(**{name: value})
                    )
                    self.assertEqual(response.status_code, 400)
        self.assertEqual(TipaxSettings.objects.count(), 0)


class LogTargetTests(ApiTestBase):
    def test_log_points_to_the_settings_row(self):
        self.put_settings()
        log = AuditLog.objects.get(action="pricing.tipax_settings_updated")
        self.assertEqual(log.target_type, TipaxSettings._meta.label_lower)
        self.assertEqual(log.target_id, "1")


class RepeatSaveTests(ApiTestBase):
    def test_a_save_without_changes_returns_the_settings(self):
        first = self.put_settings()
        again = self.put_settings()
        kept = self.put_settings(body_without("password"))
        for response in (again, kept):
            self.assertEqual(response.status_code, 200)
            self.assertEqual(set(response.json()), SETTINGS_KEYS)
            self.assertEqual(response.json(), first.json())