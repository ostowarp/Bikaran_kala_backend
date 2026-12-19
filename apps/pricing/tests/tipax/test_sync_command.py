"""Tests for the sync_tipax_locations management command."""

from io import StringIO
from unittest import mock

from django.core.management import call_command
from django.core.management.base import CommandError

from apps.core.models import AuditLog
from apps.pricing.models import TipaxCity, TipaxState
from apps.pricing.shipping.tipax.client import TipaxClient
from apps.pricing.shipping.tipax.errors import (
    TipaxBadResponseError,
    TipaxNetworkError,
    TipaxNotConfiguredError,
)
from apps.pricing.shipping.tipax.locations_services import LOCATIONS_SYNCED

from .base import API_URL, PASSWORD, TOKEN_URL, USERNAME
from .db_base import (
    CacheGuardBase,
    LocationsTestBase,
    WatchedTransport,
    city,
    make_settings,
    state,
)

CLIENT_PATH = "apps.pricing.shipping.tipax.locations_services.TipaxClient"
SYNC_PATH = (
    "apps.pricing.management.commands.sync_tipax_locations."
    "sync_tipax_locations"
)
GOOD_STATES = [state(1, "Alborz")]
GOOD_CITIES = [city(10, "Karaj", 1)]


def run_command():
    out = StringIO()
    call_command("sync_tipax_locations", stdout=out)
    return out.getvalue()


class CommandSuccessTests(LocationsTestBase):
    def run_with(self, states, cities):
        client = self.make_client(states, cities)
        with mock.patch(CLIENT_PATH, return_value=client):
            return run_command()

    def test_prints_the_counts(self):
        states = [state(1, "A"), state(2, "B")]
        lines = self.run_with(states, GOOD_CITIES).splitlines()
        self.assertEqual(
            lines,
            [
                "states: total=2 added=2 updated=0 deleted=0",
                "cities: total=1 added=1 updated=0 deleted=0",
            ],
        )

    def test_rows_are_stored(self):
        self.run_with(GOOD_STATES, GOOD_CITIES)
        self.assertEqual(TipaxState.objects.count(), 1)
        self.assertEqual(TipaxCity.objects.count(), 1)

    def test_second_run_prints_the_changes(self):
        self.run_with([state(1, "A"), state(2, "B")], GOOD_CITIES)
        lines = self.run_with([state(1, "A2")], GOOD_CITIES).splitlines()
        self.assertEqual(
            lines,
            [
                "states: total=1 added=0 updated=1 deleted=1",
                "cities: total=1 added=0 updated=0 deleted=0",
            ],
        )

    def test_log_has_no_actor(self):
        self.run_with(GOOD_STATES, GOOD_CITIES)
        logs = AuditLog.objects.filter(action=LOCATIONS_SYNCED)
        self.assertEqual(logs.count(), 1)
        self.assertIsNone(logs.get().actor)


class CommandFailureTests(CacheGuardBase):
    def fail_with(self, client, error):
        with mock.patch(CLIENT_PATH, return_value=client):
            with self.assertRaises(CommandError) as caught:
                run_command()
        text = str(caught.exception)
        self.assertIn(error.default_code, text)
        self.assertNotIn(PASSWORD, text)
        self.assert_cache_untouched()
        return text

    def test_bad_answer(self):
        client = self.make_client([], GOOD_CITIES)
        text = self.fail_with(client, TipaxBadResponseError)
        self.assertNotIn("in the answer", text)

    def test_network_failure(self):
        transport = WatchedTransport(OSError("down"), OSError("down"))
        client = TipaxClient(
            TOKEN_URL, API_URL, USERNAME, PASSWORD, transport=transport
        )
        self.fail_with(client, TipaxNetworkError)

    def test_not_configured(self):
        make_settings(password="")
        self.fail_with(None, TipaxNotConfiguredError)

    def test_other_errors_are_not_hidden(self):
        with mock.patch(SYNC_PATH, side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                run_command()