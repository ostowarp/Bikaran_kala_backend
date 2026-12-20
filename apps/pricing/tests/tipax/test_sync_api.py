"""The sync endpoint of the Tipax admin API."""

from unittest import mock

from apps.core.models import AuditLog
from apps.pricing.models import TipaxCity, TipaxState
from apps.pricing.shipping.tipax.client import TipaxClient
from apps.pricing.shipping.tipax.locations_services import LOCATIONS_SYNCED

from .api_base import ApiMixin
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
GOOD_STATES = [state(1, "Alborz")]
GOOD_CITIES = [city(10, "Karaj", 1)]


class SyncApiTests(ApiMixin, LocationsTestBase):
    def sync(self, client, body=None):
        with mock.patch(CLIENT_PATH, return_value=client):
            return self.admin.post(self.sync_url, body, format="json")

    def test_returns_the_counts(self):
        states = [state(1, "A"), state(2, "B")]
        client = self.make_client(states, GOOD_CITIES)
        response = self.sync(client, {})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "states": {
                    "total": 2, "added": 2, "updated": 0, "deleted": 0,
                },
                "cities": {
                    "total": 1, "added": 1, "updated": 0, "deleted": 0,
                },
            },
        )
        self.assertEqual(TipaxState.objects.count(), 2)
        self.assertEqual(TipaxCity.objects.count(), 1)
        self.assertNotIn(PASSWORD.encode(), response.content)

    def test_empty_body_is_fine(self):
        client = self.make_client(GOOD_STATES, GOOD_CITIES)
        self.assertEqual(self.sync(client).status_code, 200)

    def test_log_has_the_admin_as_actor(self):
        client = self.make_client(GOOD_STATES, GOOD_CITIES)
        self.sync(client, {})
        log = AuditLog.objects.filter(action=LOCATIONS_SYNCED).get()
        self.assertEqual(log.actor_id, self.admin_user.pk)

    def test_unknown_key_is_refused_before_any_call(self):
        client = self.make_client(GOOD_STATES, GOOD_CITIES)
        self.assertEqual(self.sync(client, {"x": 1}).status_code, 400)
        self.assertEqual(len(self.transport.calls), 0)
        self.assertEqual(TipaxState.objects.count(), 0)


class SyncFailureTests(ApiMixin, CacheGuardBase):
    def fail(self, client, status):
        with mock.patch(CLIENT_PATH, return_value=client):
            response = self.admin.post(self.sync_url, {}, format="json")
        self.assertEqual(response.status_code, status)
        self.assertNotIn(PASSWORD.encode(), response.content)
        self.assert_cache_untouched()

    def test_bad_answer_gives_502(self):
        self.fail(self.make_client([], GOOD_CITIES), 502)

    def test_network_failure_gives_503(self):
        transport = WatchedTransport(OSError("down"), OSError("down"))
        client = TipaxClient(
            TOKEN_URL, API_URL, USERNAME, PASSWORD, transport=transport
        )
        self.fail(client, 503)

    def test_not_configured_gives_503(self):
        make_settings(password="")
        self.fail(None, 503)