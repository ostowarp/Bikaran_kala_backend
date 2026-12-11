from apps.access.factories import add_member, make_store, make_user
from apps.core.models import AuditLog
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.parties.models import Party
from apps.parties.tests.base import make_party
from apps.parties.tests.test_customer_api import (
    CUSTOMER_CREATE,
    CUSTOMER_UPDATE,
    CUSTOMER_VIEW,
    FIELDS,
    SUPPLIER_CREATE,
    SUPPLIER_UPDATE,
    SUPPLIER_VIEW,
    CustomerApiBase,
    customer_url,
    detail_url,
)

NAME = (
    "\u0628\u0627\u0632\u0631\u06af\u0627\u0646\u06cc "
    "\u0622\u0631\u06cc\u0646"
)
TAG = "\u0639\u0645\u062f\u0647"
PHONE = "02112345678"
MOBILE = "09121234567"
LEGAL_ID = "10101234567"
NATIONAL_ID = "0012345678"
ACTIONS = ("activate", "deactivate")
PERSON = {"kind": "person", "name": "Ali"}


def supplier_url(store_id):
    return f"/api/v1/stores/{store_id}/suppliers/"


def supplier_detail_url(store_id, party_id):
    return f"{supplier_url(store_id)}{party_id}/"


class SupplierApiBase(CustomerApiBase):
    def setUp(self):
        super().setUp()
        self.url = supplier_url(self.store.pk)

    def detail(self, party):
        return supplier_detail_url(self.store.pk, party.pk)

    def make_supplier(self, name="Sup", **extra):
        return make_party(
            self.store,
            name,
            is_customer=False,
            is_supplier=True,
            **extra,
        )

    def make_both(self, name="Both", **extra):
        return make_party(self.store, name, is_supplier=True, **extra)

    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def patch(self, party, data, client=None):
        return (client or self.client).patch(
            self.detail(party),
            data,
            format="json",
        )

    def toggle(self, party, action, client=None):
        return (client or self.client).post(
            f"{self.detail(party)}{action}/",
            {},
            format="json",
        )

    def events(self, action):
        return AuditLog.objects.filter(action=action)


class SupplierPermissionTests(SupplierApiBase):
    def test_anonymous_user_is_rejected(self):
        response = client_for().get(self.url)
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        response = client_for(make_user()).get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_another_store_owner_gets_404(self):
        other_owner, _ = make_store()
        response = client_for(other_owner).get(self.url)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        response = self.member_client().get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_view_permission_allows_list_and_detail(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_VIEW)
        listing = client.get(self.url)
        detail = client.get(self.detail(party))
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)

    def test_customer_view_does_not_open_supplier_paths(self):
        party = self.make_both()
        client = self.member_client(CUSTOMER_VIEW)
        listing = client.get(self.url)
        detail = client.get(self.detail(party))
        self.assertEqual(listing.status_code, 403)
        self.assertEqual(detail.status_code, 403)

    def test_supplier_view_does_not_open_customer_paths(self):
        party = self.make_both()
        client = self.member_client(SUPPLIER_VIEW)
        listing = client.get(customer_url(self.store.pk))
        detail = client.get(detail_url(self.store.pk, party.pk))
        self.assertEqual(listing.status_code, 403)
        self.assertEqual(detail.status_code, 403)

    def test_view_only_member_cannot_create(self):
        client = self.member_client(SUPPLIER_VIEW)
        response = self.post(PERSON, client)
        self.assertEqual(response.status_code, 403)

    def test_customer_create_is_not_enough(self):
        client = self.member_client(CUSTOMER_CREATE)
        response = self.post(PERSON, client)
        self.assertEqual(response.status_code, 403)

    def test_create_permission_also_grants_view(self):
        client = self.member_client(SUPPLIER_CREATE)
        created = self.post(PERSON, client)
        listing = client.get(self.url)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(listing.status_code, 200)

    def test_missing_store_is_checked_before_invalid_body(self):
        response = self.client.post(
            supplier_url(999999),
            {"unknown": "value"},
            format="json",
        )
        self.assertEqual(response.status_code, 404)

    def test_permission_is_checked_before_body(self):
        client = self.member_client(SUPPLIER_VIEW)
        response = self.post({"unknown": 1}, client)
        self.assertEqual(response.status_code, 403)

    def test_multipart_is_rejected(self):
        response = self.client.post(
            self.url,
            {"name": "Bob"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)


class SupplierRoleSeparationTests(SupplierApiBase):
    def test_list_has_only_suppliers_of_this_store(self):
        supplier = self.make_supplier("Sup")
        both = self.make_both("Both")
        make_party(self.store, "Cust")
        _, other = make_store()
        make_party(other, "Foreign", is_customer=False, is_supplier=True)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        ids = {row["id"] for row in response.data["results"]}
        self.assertEqual(ids, {supplier.pk, both.pk})

    def test_customer_only_party_gets_404_on_supplier_detail(self):
        customer = make_party(self.store, "Cust")
        response = self.client.get(self.detail(customer))
        self.assertEqual(response.status_code, 404)

    def test_party_of_another_store_gets_404(self):
        _, other = make_store()
        foreign = make_party(
            other,
            "Foreign",
            is_customer=False,
            is_supplier=True,
        )
        url = supplier_detail_url(self.store.pk, foreign.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_both_party_is_visible_on_both_paths(self):
        party = self.make_both()
        as_supplier = self.client.get(self.detail(party))
        as_customer = self.client.get(detail_url(self.store.pk, party.pk))
        self.assertEqual(as_supplier.status_code, 200)
        self.assertEqual(as_customer.status_code, 200)
        for response in (as_supplier, as_customer):
            self.assertTrue(response.data["is_supplier"])
            self.assertTrue(response.data["is_customer"])

    def test_output_has_all_fields(self):
        party = self.make_supplier()
        response = self.client.get(self.detail(party))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)

    def test_inactive_supplier_is_listed(self):
        party = self.make_supplier(is_active=False)
        response = self.client.get(self.url)
        ids = [row["id"] for row in response.data["results"]]
        self.assertIn(party.pk, ids)


class SupplierListFilterTests(SupplierApiBase):
    def ids(self, **params):
        response = self.client.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return {row["id"] for row in response.data["results"]}

    def test_search_by_name_ignores_customers(self):
        alpha = self.make_supplier("Alpha Trading")
        self.make_supplier("Beta")
        make_party(self.store, "Alpha Customer")
        self.assertEqual(self.ids(search="alpha"), {alpha.pk})

    def test_filter_by_kind(self):
        self.make_supplier("Pat")
        company = self.make_supplier("Acme", kind="company")
        self.assertEqual(self.ids(kind="company"), {company.pk})

    def test_filter_by_active_state(self):
        self.make_supplier("On")
        off = self.make_supplier("Off", is_active=False)
        self.assertEqual(self.ids(is_active="false"), {off.pk})

    def test_filter_by_tag(self):
        tagged = self.make_supplier("Tagged", tags=["wholesale"])
        self.make_supplier("Plain")
        self.assertEqual(self.ids(tag="wholesale"), {tagged.pk})

    def test_pagination(self):
        for name in ("A", "B", "C"):
            self.make_supplier(name)
        response = self.client.get(self.url, {"page_size": 2})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 3)
        self.assertEqual(len(response.data["results"]), 2)

    def test_invalid_kind_is_rejected(self):
        response = self.client.get(self.url, {"kind": "alien"})
        self.assertEqual(response.status_code, 400)


class SupplierCreateTests(SupplierApiBase):
    def company_body(self, **extra):
        body = {
            "kind": "company",
            "name": NAME,
            "phone": PHONE,
            "registration_number": "123456",
            "legal_national_id": LEGAL_ID,
            "tags": [TAG],
            "is_customer": True,
        }
        body.update(extra)
        return body

    def count(self):
        return Party.objects.filter(store=self.store).count()

    def test_company_supplier_that_is_also_a_customer(self):
        response = self.post(self.company_body())
        self.assertEqual(response.status_code, 201)
        data = response.data
        self.assertEqual(set(data), FIELDS)
        self.assertTrue(data["is_supplier"])
        self.assertTrue(data["is_customer"])
        self.assertEqual(data["kind"], "company")
        self.assertEqual(data["name"], NAME)
        self.assertEqual(data["tags"], [TAG])
        self.assertEqual(data["legal_national_id"], LEGAL_ID)
        row = Party.objects.get(pk=data["id"])
        self.assertEqual(row.store_id, self.store.pk)

    def test_default_roles_are_supplier_only(self):
        response = self.post(PERSON)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["is_supplier"])
        self.assertFalse(response.data["is_customer"])

    def test_new_supplier_is_hidden_on_customer_path(self):
        created = self.post(PERSON)
        url = detail_url(self.store.pk, created.data["id"])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 404)

    def test_both_permissions_create_both_roles(self):
        client = self.member_client(SUPPLIER_CREATE, CUSTOMER_CREATE)
        response = self.post(self.company_body(), client)
        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data["is_supplier"])
        self.assertTrue(response.data["is_customer"])

    def test_second_role_needs_customer_create(self):
        client = self.member_client(SUPPLIER_CREATE)
        response = self.post(self.company_body(), client)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.count(), 0)

    def test_false_second_role_needs_no_extra_permission(self):
        client = self.member_client(SUPPLIER_CREATE)
        body = {**PERSON, "is_customer": False}
        response = self.post(body, client)
        self.assertEqual(response.status_code, 201)

    def test_supplier_role_cannot_be_turned_off(self):
        body = {**PERSON, "is_supplier": False, "is_customer": True}
        response = self.post(body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_supplier", details(response))
        self.assertEqual(self.count(), 0)

    def test_supplier_off_is_400_even_without_customer_permission(self):
        client = self.member_client(SUPPLIER_CREATE)
        body = {**PERSON, "is_supplier": False, "is_customer": True}
        response = self.post(body, client)
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_supplier", details(response))

    def test_roles_must_be_real_booleans(self):
        for field in ("is_supplier", "is_customer"):
            for value in ("true", 1):
                with self.subTest(field=field, value=value):
                    response = self.post({**PERSON, field: value})
                    self.assertEqual(response.status_code, 400)
                    self.assertIn(field, details(response))

    def test_name_is_required(self):
        response = self.post({"kind": "person"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", details(response))

    def test_unknown_field_is_rejected(self):
        response = self.post({**PERSON, "bogus": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("bogus", details(response))

    def test_legal_id_is_unique_across_roles(self):
        make_party(
            self.store,
            "First",
            kind="company",
            legal_national_id=LEGAL_ID,
        )
        response = self.post(self.company_body())
        self.assertEqual(response.status_code, 400)
        self.assertIn("legal_national_id", details(response))

    def test_creation_is_logged(self):
        response = self.post(PERSON)
        self.assertEqual(response.status_code, 201)
        event = self.events("party.created").get()
        self.assertEqual(event.metadata, {"kind": "person"})
        self.assertEqual(event.actor_id, self.owner.pk)
        self.assertEqual(event.store_id, self.store.pk)
        self.assertEqual(event.target_id, str(response.data["id"]))


class SupplierUpdateTests(SupplierApiBase):
    def test_update_member_can_edit(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch(party, {"phone": MOBILE}, client)
        self.assertEqual(response.status_code, 200)
        party.refresh_from_db()
        self.assertEqual(party.phone, MOBILE)

    def test_view_only_member_gets_403(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_VIEW)
        response = self.patch(party, {"phone": MOBILE}, client)
        self.assertEqual(response.status_code, 403)

    def test_create_only_member_gets_403(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_CREATE)
        response = self.patch(party, {"phone": MOBILE}, client)
        self.assertEqual(response.status_code, 403)

    def test_customer_update_is_not_enough(self):
        party = self.make_supplier()
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch(party, {"phone": MOBILE}, client)
        self.assertEqual(response.status_code, 403)

    def test_customer_only_party_gets_404(self):
        customer = make_party(self.store, "Cust")
        before = customer.phone
        response = self.patch(customer, {"phone": MOBILE})
        self.assertEqual(response.status_code, 404)
        customer.refresh_from_db()
        self.assertEqual(customer.phone, before)

    def test_put_and_delete_are_not_allowed(self):
        party = self.make_supplier()
        put = self.client.put(
            self.detail(party),
            {"name": "X"},
            format="json",
        )
        delete = self.client.delete(self.detail(party))
        self.assertEqual(put.status_code, 405)
        self.assertEqual(delete.status_code, 405)

    def test_adding_customer_role_needs_customer_update(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch(party, {"is_customer": True}, client)
        self.assertEqual(response.status_code, 403)
        party.refresh_from_db()
        self.assertFalse(party.is_customer)

    def test_adding_customer_role_with_both_permissions(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_UPDATE, CUSTOMER_UPDATE)
        response = self.patch(party, {"is_customer": True}, client)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_customer"])
        self.assertTrue(response.data["is_supplier"])

    def test_owner_can_add_customer_role(self):
        party = self.make_supplier()
        response = self.patch(party, {"is_customer": True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_customer"])

    def test_unchanged_false_role_needs_no_extra_permission(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch(party, {"is_customer": False}, client)
        self.assertEqual(response.status_code, 200)

    def test_unchanged_true_role_needs_no_extra_permission(self):
        party = self.make_both()
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch(
            party,
            {"is_customer": True, "phone": MOBILE},
            client,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["phone"], MOBILE)

    def test_removing_customer_role_needs_customer_update(self):
        party = self.make_both()
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch(party, {"is_customer": False}, client)
        self.assertEqual(response.status_code, 403)
        party.refresh_from_db()
        self.assertTrue(party.is_customer)

    def test_removing_customer_role_with_both_permissions(self):
        party = self.make_both()
        client = self.member_client(SUPPLIER_UPDATE, CUSTOMER_UPDATE)
        response = self.patch(party, {"is_customer": False}, client)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_customer"])

    def test_own_role_can_be_removed_when_other_role_stays(self):
        party = self.make_both()
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch(party, {"is_supplier": False}, client)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_supplier"])
        self.assertTrue(response.data["is_customer"])
        gone = self.client.get(self.detail(party))
        still = self.client.get(detail_url(self.store.pk, party.pk))
        self.assertEqual(gone.status_code, 404)
        self.assertEqual(still.status_code, 200)

    def test_last_role_cannot_be_removed(self):
        party = self.make_supplier()
        response = self.patch(party, {"is_supplier": False})
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_supplier", details(response))
        party.refresh_from_db()
        self.assertTrue(party.is_supplier)

    def test_body_error_comes_before_role_permission(self):
        party = self.make_supplier()
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch(
            party,
            {"is_customer": True, "bogus": 1},
            client,
        )
        self.assertEqual(response.status_code, 400)

    def test_kind_change_through_supplier_path(self):
        party = self.make_supplier("Pat", national_id=NATIONAL_ID)
        response = self.patch(
            party,
            {"kind": "company", "registration_number": "654321"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["kind"], "company")
        self.assertEqual(response.data["national_id"], "")
        self.assertEqual(self.events("party.kind_changed").count(), 1)

    def test_old_kind_field_with_kind_change_is_rejected(self):
        party = self.make_supplier("Pat", national_id=NATIONAL_ID)
        response = self.patch(
            party,
            {"kind": "company", "national_id": NATIONAL_ID},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("national_id", details(response))

    def test_unknown_field_is_rejected(self):
        party = self.make_supplier()
        response = self.patch(party, {"bogus": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("bogus", details(response))


class SupplierActiveTests(SupplierApiBase):
    def setUp(self):
        super().setUp()
        self.party = self.make_supplier("Alice")

    def check_status(self, expected, client=None):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.toggle(self.party, action, client)
                self.assertEqual(response.status_code, expected)

    def test_anonymous_user_is_rejected(self):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.toggle(self.party, action, client_for())
                self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        self.check_status(404, client_for(make_user()))

    def test_another_store_owner_gets_404(self):
        other_owner, _ = make_store()
        self.check_status(404, client_for(other_owner))

    def test_member_without_permission_gets_403(self):
        self.check_status(403, self.member_client())

    def test_view_only_member_gets_403(self):
        self.check_status(403, self.member_client(SUPPLIER_VIEW))

    def test_customer_update_is_not_enough(self):
        self.check_status(403, self.member_client(CUSTOMER_UPDATE))

    def test_supplier_update_is_allowed(self):
        self.check_status(200, self.member_client(SUPPLIER_UPDATE))

    def test_customer_only_party_gets_404(self):
        customer = make_party(self.store, "Cust")
        response = self.toggle(customer, "deactivate")
        self.assertEqual(response.status_code, 404)
        customer.refresh_from_db()
        self.assertTrue(customer.is_active)

    def test_party_of_another_store_gets_404(self):
        _, other = make_store()
        foreign = make_party(
            other,
            "Foreign",
            is_customer=False,
            is_supplier=True,
        )
        response = self.toggle(foreign, "deactivate")
        self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertTrue(foreign.is_active)

    def test_deactivate_then_activate_returns_full_record(self):
        off = self.toggle(self.party, "deactivate")
        self.assertEqual(off.status_code, 200)
        self.assertEqual(set(off.data), FIELDS)
        self.assertFalse(off.data["is_active"])
        on = self.toggle(self.party, "activate")
        self.assertEqual(on.status_code, 200)
        self.assertTrue(on.data["is_active"])

    def test_repeating_an_action_logs_once(self):
        first = self.toggle(self.party, "deactivate")
        second = self.toggle(self.party, "deactivate")
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.events("party.deactivated").count(), 1)

    def test_inactive_supplier_stays_visible(self):
        self.toggle(self.party, "deactivate")
        detail = self.client.get(self.detail(self.party))
        self.assertEqual(detail.status_code, 200)
        self.assertFalse(detail.data["is_active"])
        listing = self.client.get(self.url)
        ids = [row["id"] for row in listing.data["results"]]
        self.assertIn(self.party.pk, ids)

    def test_each_change_is_logged_with_actor_and_target(self):
        self.toggle(self.party, "deactivate")
        self.toggle(self.party, "activate")
        off = self.events("party.deactivated").get()
        on = self.events("party.activated").get()
        for event in (off, on):
            self.assertEqual(event.actor_id, self.owner.pk)
            self.assertEqual(event.store_id, self.store.pk)
            self.assertEqual(event.target_id, str(self.party.pk))

    def test_other_http_methods_are_not_allowed(self):
        url = f"{self.detail(self.party)}activate/"
        get = self.client.get(url)
        put = self.client.put(url, {}, format="json")
        delete = self.client.delete(url)
        self.assertEqual(get.status_code, 405)
        self.assertEqual(put.status_code, 405)
        self.assertEqual(delete.status_code, 405)