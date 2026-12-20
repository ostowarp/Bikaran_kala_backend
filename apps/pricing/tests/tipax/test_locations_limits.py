"""Tests for sync_tipax_locations: the edges of the allowed values."""

from apps.pricing.models import TipaxCity, TipaxState
from apps.pricing.shipping.tipax.locations_services import (
    sync_tipax_locations,
)

from .db_base import CacheGuardBase, LocationsTestBase, city, state

ID_MIN = -2147483648
ID_MAX = 2147483647
GOOD_STATES = [state(1, "Alborz")]
GOOD_CITIES = [city(10, "Karaj", 1)]


class AcceptedEdgeTests(LocationsTestBase):
    def test_ids_on_the_limits(self):
        states = [state(ID_MIN, "A"), state(ID_MAX, "B")]
        client = self.make_client(states, GOOD_CITIES)
        sync_tipax_locations(client=client)
        found = TipaxState.objects.order_by("tipax_id")
        ids = list(found.values_list("tipax_id", flat=True))
        self.assertEqual(ids, [ID_MIN, ID_MAX])

    def test_title_of_exactly_100(self):
        cities = [city(10, "a" * 100, 1)]
        client = self.make_client(GOOD_STATES, cities)
        sync_tipax_locations(client=client)
        row = TipaxCity.objects.get(tipax_id=10)
        self.assertEqual(len(row.title), 100)

    def test_spaces_around_a_100_title_do_not_count(self):
        cities = [city(10, "  " + "a" * 100 + "  ", 1)]
        client = self.make_client(GOOD_STATES, cities)
        sync_tipax_locations(client=client)
        row = TipaxCity.objects.get(tipax_id=10)
        self.assertEqual(row.title, "a" * 100)


class RejectedEdgeTests(CacheGuardBase):
    def test_id_is_one_below_the_limit(self):
        self.assert_rejected([state(ID_MIN - 1, "A")], GOOD_CITIES)

    def test_state_id_of_a_city_is_too_big(self):
        bad = [city(10, "A", ID_MAX + 1)]
        self.assert_rejected(GOOD_STATES, bad)

    def test_state_id_of_a_city_is_too_small(self):
        bad = [city(10, "A", ID_MIN - 1)]
        self.assert_rejected(GOOD_STATES, bad)