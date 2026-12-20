"""Tests for sync_tipax_locations: bad answers and bad settings."""

from unittest import mock

from apps.pricing.models import TipaxSettings, TipaxState
from apps.pricing.shipping.tipax.client import TipaxClient
from apps.pricing.shipping.tipax.errors import (
    TipaxAuthError,
    TipaxNetworkError,
    TipaxNotConfiguredError,
    TipaxSettingsChangedError,
)
from apps.pricing.shipping.tipax.locations_services import (
    sync_tipax_locations,
)

from .base import API_URL, PASSWORD, TOKEN_URL, USERNAME, body
from .db_base import (
    CacheGuardBase,
    WatchedTransport,
    city,
    make_settings,
    state,
)

GOOD_STATES = [state(1, "Alborz")]
GOOD_CITIES = [city(10, "Karaj", 1)]
CLIENT_PATH = "apps.pricing.shipping.tipax.locations_services.TipaxClient"


class BadAnswerTests(CacheGuardBase):
    def test_empty_states_list(self):
        self.assert_rejected([], GOOD_CITIES)

    def test_empty_cities_list(self):
        self.assert_rejected(GOOD_STATES, [])

    def test_state_without_title(self):
        self.assert_rejected([{"id": 1}], GOOD_CITIES)

    def test_city_with_blank_title(self):
        self.assert_rejected(GOOD_STATES, [city(10, "   ", 1)])

    def test_title_of_only_zero_width_characters(self):
        self.assert_rejected([state(1, "\u200c")], GOOD_CITIES)

    def test_title_longer_than_100(self):
        self.assert_rejected(GOOD_STATES, [city(10, "a" * 101, 1)])

    def test_id_is_text(self):
        self.assert_rejected([{"id": "5", "title": "A"}], GOOD_CITIES)

    def test_id_is_boolean(self):
        self.assert_rejected([{"id": True, "title": "A"}], GOOD_CITIES)

    def test_id_is_missing(self):
        self.assert_rejected([{"title": "A"}], GOOD_CITIES)

    def test_id_is_a_fraction(self):
        self.assert_rejected([{"id": 1.5, "title": "A"}], GOOD_CITIES)

    def test_id_is_too_big(self):
        self.assert_rejected([state(2147483648, "A")], GOOD_CITIES)

    def test_duplicate_state_id(self):
        self.assert_rejected([state(1, "A"), state(1, "B")], GOOD_CITIES)

    def test_duplicate_city_id(self):
        cities = [city(10, "A", 1), city(10, "B", 1)]
        self.assert_rejected(GOOD_STATES, cities)

    def test_state_id_of_a_city_is_text(self):
        bad = [{"id": 10, "title": "A", "stateId": "abc"}]
        self.assert_rejected(GOOD_STATES, bad)

    def test_state_id_of_a_city_is_boolean(self):
        bad = [{"id": 10, "title": "A", "stateId": True}]
        self.assert_rejected(GOOD_STATES, bad)


class NotConfiguredTests(CacheGuardBase):
    def test_no_settings_row(self):
        TipaxSettings.objects.all().delete()
        with mock.patch(CLIENT_PATH) as built:
            with self.assertRaises(TipaxNotConfiguredError):
                sync_tipax_locations()
        built.assert_not_called()

    def test_empty_field_stops_before_any_client(self):
        for name in ("token_url", "api_base_url", "username", "password"):
            with self.subTest(name):
                make_settings(**{name: ""})
                with mock.patch(CLIENT_PATH) as built:
                    with self.assertRaises(TipaxNotConfiguredError):
                        sync_tipax_locations()
                built.assert_not_called()
                self.assert_cache_untouched()

    def test_plain_http_address_is_refused(self):
        for name in ("token_url", "api_base_url"):
            with self.subTest(name):
                make_settings(**{name: "http://plain.example"})
                with self.assertRaises(TipaxNotConfiguredError):
                    sync_tipax_locations()
                self.assert_cache_untouched()

    def test_client_is_built_from_the_settings(self):
        client = self.make_client(GOOD_STATES, GOOD_CITIES)
        with mock.patch(CLIENT_PATH, return_value=client) as built:
            result = sync_tipax_locations()
        built.assert_called_once_with(
            TOKEN_URL, API_URL, USERNAME, PASSWORD
        )
        self.assertEqual(result["states"]["added"], 1)


class SettingsChangedTests(CacheGuardBase):
    def check(self, **values):
        def hook(number):
            if number == 3:
                TipaxSettings.objects.filter(pk=1).update(**values)

        self.assert_rejected(
            GOOD_STATES,
            GOOD_CITIES,
            error=TipaxSettingsChangedError,
            hook=hook,
        )

    def test_api_base_url_changed(self):
        self.check(api_base_url="https://other.example")

    def test_token_url_changed(self):
        self.check(token_url="https://other.example/Token")

    def test_username_changed(self):
        self.check(username="user2")

    def test_password_changed(self):
        self.check(password="new-pass-9")

    def test_row_deleted(self):
        client = self.make_client(GOOD_STATES, GOOD_CITIES)

        def hook(number):
            if number == 3:
                TipaxSettings.objects.filter(pk=1).delete()

        self.transport.hook = hook
        with self.assertRaises(TipaxSettingsChangedError):
            sync_tipax_locations(client=client)
        found = list(TipaxState.objects.values_list("tipax_id", flat=True))
        self.assertEqual(found, [900])

    def test_error_is_a_conflict(self):
        self.assertEqual(TipaxSettingsChangedError.status_code, 409)


class FailureTests(CacheGuardBase):
    def client_with(self, *steps):
        transport = WatchedTransport(*steps)
        return TipaxClient(
            TOKEN_URL, API_URL, USERNAME, PASSWORD, transport=transport
        )

    def test_network_failure_keeps_the_cache(self):
        client = self.client_with(OSError("down"), OSError("down"))
        with self.assertRaises(TipaxNetworkError):
            sync_tipax_locations(client=client)
        self.assert_cache_untouched()

    def test_rejected_login_keeps_the_cache(self):
        client = self.client_with((400, body({"message": "bad login"})))
        with self.assertRaises(TipaxAuthError):
            sync_tipax_locations(client=client)
        self.assert_cache_untouched()