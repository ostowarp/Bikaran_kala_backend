"""Tests for sync_tipax_locations: the audit log and odd answers."""

from unittest import mock

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.pricing.shipping.tipax.locations_services import (
    LOCATIONS_SYNCED,
    sync_tipax_locations,
)

from .base import PASSWORD, TOKEN
from .db_base import CacheGuardBase, LocationsTestBase, city, state

GOOD_STATES = [state(1, "Alborz")]
GOOD_CITIES = [city(10, "Karaj", 1)]
LOG_PATH = "apps.pricing.shipping.tipax.locations_services.log_event"


class LogTests(LocationsTestBase):
    def run_sync(self, actor=None):
        client = self.make_client(GOOD_STATES, GOOD_CITIES)
        return sync_tipax_locations(actor=actor, client=client)

    def one_log(self):
        logs = AuditLog.objects.filter(action=LOCATIONS_SYNCED)
        self.assertEqual(logs.count(), 1)
        return logs.get()

    def test_log_without_actor(self):
        self.run_sync()
        log = self.one_log()
        self.assertIsNone(log.actor)
        self.assertIsNone(log.store_id)
        self.assertEqual(log.target_type, "pricing.tipaxsettings")
        self.assertEqual(log.target_id, "1")

    def test_log_with_actor(self):
        user = make_user()
        self.run_sync(actor=user)
        self.assertEqual(self.one_log().actor_id, user.pk)

    def test_counts_are_in_the_metadata(self):
        self.run_sync()
        expected = {"states_count": 1, "cities_count": 1}
        self.assertEqual(self.one_log().metadata, expected)

    def test_no_secret_in_the_log(self):
        self.run_sync()
        log = self.one_log()
        for key in log.metadata:
            self.assertNotIn("password", key.lower())
            self.assertNotIn("token", key.lower())
        self.assertNotIn(PASSWORD, str(log.metadata))
        self.assertNotIn(TOKEN, str(log.metadata))

    def test_every_success_adds_one_log(self):
        self.run_sync()
        self.run_sync()
        logs = AuditLog.objects.filter(action=LOCATIONS_SYNCED)
        self.assertEqual(logs.count(), 2)


class OddAnswerTests(CacheGuardBase):
    def test_states_answer_is_a_list_of_text(self):
        self.assert_rejected(["text"], GOOD_CITIES)

    def test_cities_answer_is_a_list_of_text(self):
        self.assert_rejected(GOOD_STATES, ["text"])

    def test_answer_is_an_object_not_a_list(self):
        self.assert_rejected({"id": 1}, GOOD_CITIES)

    def test_one_item_is_not_an_object(self):
        self.assert_rejected([state(1, "A"), 5], GOOD_CITIES)

    def test_failed_log_rolls_the_cache_back(self):
        client = self.make_client(GOOD_STATES, GOOD_CITIES)
        with mock.patch(LOG_PATH, side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                sync_tipax_locations(client=client)
        self.assert_cache_untouched()