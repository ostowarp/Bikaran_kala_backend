"""Tests for sync_tipax_locations: the normal cases."""

from django.db import connection

from apps.pricing.models import TipaxCity, TipaxSettings, TipaxState
from apps.pricing.shipping.tipax.locations_services import (
    sync_tipax_locations,
)

from .base import API_URL
from .db_base import LocationsTestBase, city, make_settings, state

STATES = [state(1, "Alborz"), state(2, "Tehran")]
CITIES = [city(10, "Karaj", 1), city(20, "Tehran", 2)]


class FirstSyncTests(LocationsTestBase):
    def run_sync(self, states=STATES, cities=CITIES):
        client = self.make_client(states, cities)
        return sync_tipax_locations(client=client)

    def test_result_counts(self):
        result = self.run_sync()
        self.assertEqual(
            result["states"],
            {"total": 2, "added": 2, "updated": 0, "deleted": 0},
        )
        self.assertEqual(
            result["cities"],
            {"total": 2, "added": 2, "updated": 0, "deleted": 0},
        )

    def test_rows_are_stored(self):
        self.run_sync()
        states = TipaxState.objects.order_by("tipax_id")
        cities = TipaxCity.objects.order_by("tipax_id")
        self.assertEqual(
            list(states.values_list("tipax_id", "title")),
            [(1, "Alborz"), (2, "Tehran")],
        )
        self.assertEqual(
            list(cities.values_list("tipax_id", "tipax_state_id", "title")),
            [(10, 1, "Karaj"), (20, 2, "Tehran")],
        )

    def test_city_without_a_state(self):
        cities = [
            {"id": 30, "title": "A"},
            city(31, "B", None),
            city(32, "C", ""),
        ]
        self.run_sync(cities=cities)
        found = TipaxCity.objects.values_list("tipax_state_id", flat=True)
        self.assertEqual(list(found), [None, None, None])

    def test_titles_are_cleaned(self):
        states = [state(1, " \u064a\u0632\u062f ")]
        self.run_sync(states=states)
        row = TipaxState.objects.get(tipax_id=1)
        self.assertEqual(row.title, "\u064a\u0632\u062f")
        self.assertEqual(row.search_title, "\u06cc\u0632\u062f")

    def test_settings_remember_the_address(self):
        self.run_sync()
        row = TipaxSettings.objects.get(pk=1)
        self.assertEqual(row.synced_base_url, API_URL)
        self.assertIsNotNone(row.synced_at)

    def test_network_calls_are_outside_transactions(self):
        base = len(connection.savepoint_ids)
        self.run_sync()
        self.assertEqual(self.transport.depths, [base, base, base])


class UpdateTests(LocationsTestBase):
    def setUp(self):
        super().setUp()
        states = [state(1, "A"), state(2, "B"), state(3, "C")]
        cities = [city(10, "X", 1), city(11, "Y", 3), city(12, "Z", 2)]
        client = self.make_client(states, cities)
        sync_tipax_locations(client=client)

    def second_sync(self):
        states = [state(1, "A2"), state(2, "B"), state(4, "D")]
        cities = [city(10, "X", 2), city(12, "Z", 2), city(13, "W", 4)]
        client = self.make_client(states, cities)
        return sync_tipax_locations(client=client)

    def test_result_counts(self):
        result = self.second_sync()
        self.assertEqual(
            result["states"],
            {"total": 3, "added": 1, "updated": 1, "deleted": 1},
        )
        self.assertEqual(
            result["cities"],
            {"total": 3, "added": 1, "updated": 1, "deleted": 1},
        )

    def test_rows_after_the_second_sync(self):
        self.second_sync()
        states = TipaxState.objects.order_by("tipax_id")
        cities = TipaxCity.objects.order_by("tipax_id")
        self.assertEqual(
            list(states.values_list("tipax_id", "title")),
            [(1, "A2"), (2, "B"), (4, "D")],
        )
        self.assertEqual(
            list(cities.values_list("tipax_id", "tipax_state_id")),
            [(10, 2), (12, 2), (13, 4)],
        )

    def test_kept_rows_keep_their_database_id(self):
        before = dict(TipaxState.objects.values_list("tipax_id", "pk"))
        self.second_sync()
        after = dict(TipaxState.objects.values_list("tipax_id", "pk"))
        self.assertEqual(after[1], before[1])
        self.assertEqual(after[2], before[2])

    def test_synced_address_follows_the_settings(self):
        other = "https://other.example"
        make_settings(api_base_url=other)
        self.second_sync()
        row = TipaxSettings.objects.get(pk=1)
        self.assertEqual(row.synced_base_url, other)


class BigListTests(LocationsTestBase):
    def test_lists_longer_than_one_batch(self):
        states = [state(1, "S")]
        first = [city(i, "c%d" % i, 1) for i in range(1, 1201)]
        second = [city(i, "d%d" % i, 1) for i in range(1, 1201)]
        sync_tipax_locations(client=self.make_client(states, first))
        client = self.make_client(states, second)
        result = sync_tipax_locations(client=client)
        total = {"total": 1200, "added": 0, "updated": 1200, "deleted": 0}
        self.assertEqual(result["cities"], total)
        self.assertEqual(TipaxCity.objects.count(), 1200)
        last = TipaxCity.objects.get(tipax_id=1200)
        self.assertEqual(last.title, "d1200")