from apps.access.factories import add_member, make_store, make_user
from apps.core.models import AuditLog
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED
from apps.inventory.tests.warehouses.api_base import client_for
from apps.parties.tests.base import make_party
from apps.parties.tests.test_customer_api import (
    CUSTOMER_CREATE,
    CUSTOMER_UPDATE,
    CUSTOMER_VIEW,
    FIELDS,
    SUPPLIER_UPDATE,
    CustomerApiBase,
    detail_url,
)

ACTIONS = ("activate", "deactivate")


class CustomerActiveBase(CustomerApiBase):
    def setUp(self):
        super().setUp()
        self.party = make_party(self.store, "Alice")

    def action_url(self, action, party=None, store_id=None):
        party = party or self.party
        store_id = store_id or self.store.pk
        return f"{detail_url(store_id, party.pk)}{action}/"

    def toggle(self, action, client=None, **kwargs):
        return (client or self.client).post(
            self.action_url(action, **kwargs),
            {},
            format="json",
        )

    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def events(self, action):
        return AuditLog.objects.filter(action=action)


class CustomerActivePermissionTests(CustomerActiveBase):
    def check_status(self, expected, client=None, **kwargs):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.toggle(action, client, **kwargs)
                self.assertEqual(response.status_code, expected)

    def test_anonymous_user_is_rejected(self):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.toggle(action, client_for())
                self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        self.check_status(404, client_for(make_user()))

    def test_another_store_owner_gets_404(self):
        other_owner, _ = make_store()
        self.check_status(404, client_for(other_owner))

    def test_member_without_permission_gets_403(self):
        self.check_status(403, self.member_client())

    def test_view_only_member_gets_403(self):
        self.check_status(403, self.member_client(CUSTOMER_VIEW))

    def test_create_only_member_gets_403(self):
        self.check_status(403, self.member_client(CUSTOMER_CREATE))

    def test_supplier_update_is_not_enough_for_customers(self):
        self.check_status(403, self.member_client(SUPPLIER_UPDATE))

    def test_update_member_is_allowed(self):
        self.check_status(200, self.member_client(CUSTOMER_UPDATE))

    def test_party_of_another_store_gets_404(self):
        _, other_store = make_store()
        foreign = make_party(other_store, "Bob")
        response = self.toggle(
            "deactivate",
            party=foreign,
        )
        self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertTrue(foreign.is_active)

    def test_supplier_only_party_gets_404(self):
        supplier = make_party(
            self.store,
            "Sup",
            is_customer=False,
            is_supplier=True,
        )
        response = self.toggle("deactivate", party=supplier)
        self.assertEqual(response.status_code, 404)
        supplier.refresh_from_db()
        self.assertTrue(supplier.is_active)

    def test_missing_party_gets_404(self):
        url = f"{detail_url(self.store.pk, 999999)}deactivate/"
        response = self.client.post(url, {}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_missing_store_gets_404(self):
        self.check_status(404, store_id=999999)


class CustomerActiveTests(CustomerActiveBase):
    def test_deactivate_returns_the_full_record(self):
        response = self.toggle("deactivate")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertFalse(response.data["is_active"])
        self.party.refresh_from_db()
        self.assertFalse(self.party.is_active)

    def test_activate_an_inactive_party(self):
        party = make_party(self.store, "Old", is_active=False)
        response = self.toggle("activate", party=party)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_active"])
        party.refresh_from_db()
        self.assertTrue(party.is_active)

    def test_repeating_an_action_is_harmless(self):
        first = self.toggle("deactivate")
        second = self.toggle("deactivate")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.events("party.deactivated").count(), 1)

    def test_activating_an_active_party_logs_nothing(self):
        response = self.toggle("activate")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.events("party.activated").count(), 0)

    def test_each_change_is_logged_once(self):
        self.toggle("deactivate")
        self.toggle("activate")
        off = self.events("party.deactivated").get()
        on = self.events("party.activated").get()
        for event in (off, on):
            self.assertEqual(event.actor_id, self.owner.pk)
            self.assertEqual(event.store_id, self.store.pk)
            self.assertEqual(event.target_id, str(self.party.pk))

    def test_inactive_party_is_still_visible(self):
        self.toggle("deactivate")
        detail = self.client.get(detail_url(self.store.pk, self.party.pk))
        self.assertEqual(detail.status_code, 200)
        self.assertFalse(detail.data["is_active"])
        listing = self.client.get(self.url)
        ids = [row["id"] for row in listing.data["results"]]
        self.assertIn(self.party.pk, ids)

    def test_inactive_party_can_still_be_edited(self):
        self.toggle("deactivate")
        response = self.client.patch(
            detail_url(self.store.pk, self.party.pk),
            {"phone": "09121234567"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_active"])

    def test_other_http_methods_are_not_allowed(self):
        url = self.action_url("activate")
        get = self.client.get(url)
        put = self.client.put(url, {}, format="json")
        delete = self.client.delete(url)
        self.assertEqual(get.status_code, 405)
        self.assertEqual(put.status_code, 405)
        self.assertEqual(delete.status_code, 405)