"""Helpers for the Tipax tests that need the database."""

from django.db import connection
from django.test import TestCase

from apps.core.models import AuditLog
from apps.pricing.models import TipaxCity, TipaxSettings, TipaxState
from apps.pricing.shipping.tipax.client import (
    TipaxClient,
    clear_token_cache,
)
from apps.pricing.shipping.tipax.errors import TipaxBadResponseError
from apps.pricing.shipping.tipax.locations_services import (
    LOCATIONS_SYNCED,
    sync_tipax_locations,
)

from .base import (
    API_URL,
    PASSWORD,
    TOKEN_URL,
    USERNAME,
    FakeTransport,
    items_ok,
    login_ok,
)

OLD_URL = "https://old.example"


def make_settings(**changes):
    values = {
        "token_url": TOKEN_URL,
        "api_base_url": API_URL,
        "username": USERNAME,
        "password": PASSWORD,
    }
    values.update(changes)
    row, _ = TipaxSettings.objects.update_or_create(pk=1, defaults=values)
    return row


def state(tipax_id, title):
    return {"id": tipax_id, "title": title}


def city(tipax_id, title, state_id=None):
    return {"id": tipax_id, "title": title, "stateId": state_id}


class WatchedTransport(FakeTransport):
    """Also records how deep the transaction is at every call. A hook
    can run just before the answer is given (the argument is the
    number of the call, starting from 1).
    """

    def __init__(self, *steps):
        super().__init__(*steps)
        self.depths = []
        self.hook = None

    def __call__(self, *args):
        self.depths.append(len(connection.savepoint_ids))
        if self.hook is not None:
            self.hook(len(self.calls) + 1)
        return super().__call__(*args)


class LocationsTestBase(TestCase):
    def setUp(self):
        clear_token_cache()
        self.addCleanup(clear_token_cache)
        make_settings()

    def make_client(self, states, cities):
        clear_token_cache()
        self.transport = WatchedTransport(
            login_ok(), items_ok(states), items_ok(cities)
        )
        return TipaxClient(
            TOKEN_URL,
            API_URL,
            USERNAME,
            PASSWORD,
            transport=self.transport,
        )


class CacheGuardBase(LocationsTestBase):
    """Starts with a small old cache and checks it stays as it was."""

    def setUp(self):
        super().setUp()
        TipaxState.objects.create(
            tipax_id=900, title="Old", search_title="Old"
        )
        TipaxCity.objects.create(
            tipax_id=901, title="Old", search_title="Old"
        )
        TipaxSettings.objects.filter(pk=1).update(synced_base_url=OLD_URL)

    def assert_cache_untouched(self):
        states = list(TipaxState.objects.values_list("tipax_id", flat=True))
        cities = list(TipaxCity.objects.values_list("tipax_id", flat=True))
        self.assertEqual(states, [900])
        self.assertEqual(cities, [901])
        row = TipaxSettings.objects.get(pk=1)
        self.assertEqual(row.synced_base_url, OLD_URL)
        self.assertIsNone(row.synced_at)
        logged = AuditLog.objects.filter(action=LOCATIONS_SYNCED)
        self.assertEqual(logged.count(), 0)

    def assert_rejected(
        self, states, cities, error=TipaxBadResponseError, hook=None
    ):
        client = self.make_client(states, cities)
        self.transport.hook = hook
        with self.assertRaises(error):
            sync_tipax_locations(client=client)
        self.assert_cache_untouched()