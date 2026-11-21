from django.test import TestCase
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.core.audit import log_event


def items(response):
    data = response.data
    return data["results"] if isinstance(data, dict) else data


class StoreAuditLogApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def _url(self, store=None):
        return f"/api/v1/stores/{(store or self.store).pk}/audit-logs/"

    def _client(self, user=None):
        client = APIClient()
        if user is not None:
            client.force_authenticate(user)
        return client

    def test_anonymous_gets_401(self):
        self.assertEqual(self._client().get(self._url()).status_code, 401)

    def test_owner_sees_own_store_logs_newest_first(self):
        log_event(action="a.first", actor=self.owner, store=self.store)
        log_event(action="a.second", actor=self.owner, store=self.store)
        response = self._client(self.owner).get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [row["action"] for row in items(response)], ["a.second", "a.first"]
        )

    def test_member_with_permission_sees_logs(self):
        log_event(action="a.one", store=self.store)
        member, _ = add_member(self.store, {"audit.log.view"})
        response = self._client(member).get(self._url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(items(response)), 1)

    def test_member_without_permission_gets_403(self):
        member, _ = add_member(self.store, {"products.product.view"})
        self.assertEqual(self._client(member).get(self._url()).status_code, 403)

    def test_outsider_gets_404(self):
        outsider = make_user()
        self.assertEqual(self._client(outsider).get(self._url()).status_code, 404)

    def test_other_store_logs_are_not_visible(self):
        _, other_store = make_store()
        log_event(action="other.secret", store=other_store)
        log_event(action="mine.visible", store=self.store)
        response = self._client(self.owner).get(self._url())
        actions = [row["action"] for row in items(response)]
        self.assertEqual(actions, ["mine.visible"])

    def test_action_filter(self):
        log_event(action="x.one", store=self.store)
        log_event(action="x.two", store=self.store)
        response = self._client(self.owner).get(self._url() + "?action=x.two")
        self.assertEqual([row["action"] for row in items(response)], ["x.two"])

    def test_response_hides_ip_and_shows_actor_name(self):
        self.owner.first_name = "علی"
        self.owner.last_name = "رضایی"
        self.owner.save()
        log_event(
            action="a.b",
            actor=self.owner,
            store=self.store,
            ip_address="1.2.3.4",
        )
        row = items(self._client(self.owner).get(self._url()))[0]
        self.assertNotIn("ip_address", row)
        self.assertEqual(row["actor_name"], "علی رضایی")
        self.assertEqual(row["actor_id"], self.owner.pk)

    def test_write_methods_not_allowed(self):
        client = self._client(self.owner)
        self.assertEqual(client.post(self._url(), {}, format="json").status_code, 405)
        self.assertEqual(client.delete(self._url()).status_code, 405)