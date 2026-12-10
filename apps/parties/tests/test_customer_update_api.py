import datetime

from apps.access.factories import add_member, make_store, make_user
from apps.core.models import AuditLog
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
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

PHONE = "09121234567"
BIRTH = datetime.date(1990, 5, 1)
NATIONAL_ID = "0012345678"
LEGAL_ID = "10101234567"


class CustomerUpdateBase(CustomerApiBase):
    def setUp(self):
        super().setUp()
        self.party = make_party(self.store, "Alice")
        self.detail = detail_url(self.store.pk, self.party.pk)

    def patch(self, data, client=None, url=None):
        return (client or self.client).patch(
            url or self.detail,
            data,
            format="json",
        )

    def patch_party(self, party, data, client=None):
        url = detail_url(self.store.pk, party.pk)
        return self.patch(data, client, url)

    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def events(self, action):
        return AuditLog.objects.filter(action=action)


class CustomerUpdatePermissionTests(CustomerUpdateBase):
    def test_anonymous_user_is_rejected(self):
        response = self.patch({"phone": PHONE}, client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)

    def test_non_member_gets_404(self):
        client = client_for(make_user())
        response = self.patch({"phone": PHONE}, client)
        self.assertEqual(response.status_code, 404)

    def test_another_store_owner_gets_404(self):
        other_owner, _ = make_store()
        response = self.patch({"phone": PHONE}, client_for(other_owner))
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        response = self.patch({"phone": PHONE}, self.member_client())
        self.assertEqual(response.status_code, 403)

    def test_view_only_member_gets_403(self):
        client = self.member_client(CUSTOMER_VIEW)
        response = self.patch({"phone": PHONE}, client)
        self.assertEqual(response.status_code, 403)

    def test_create_only_member_gets_403(self):
        client = self.member_client(CUSTOMER_CREATE)
        response = self.patch({"phone": PHONE}, client)
        self.assertEqual(response.status_code, 403)

    def test_supplier_update_is_not_enough_for_customers(self):
        client = self.member_client(SUPPLIER_UPDATE)
        response = self.patch({"phone": PHONE}, client)
        self.assertEqual(response.status_code, 403)

    def test_update_member_can_edit(self):
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch({"phone": PHONE}, client)
        self.assertEqual(response.status_code, 200)
        self.party.refresh_from_db()
        self.assertEqual(self.party.phone, PHONE)

    def test_party_of_another_store_gets_404(self):
        _, other_store = make_store()
        foreign = make_party(other_store, "Bob")
        before = foreign.phone
        response = self.patch(
            {"phone": PHONE},
            url=detail_url(self.store.pk, foreign.pk),
        )
        self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.phone, before)

    def test_supplier_only_party_gets_404(self):
        supplier = make_party(
            self.store,
            "Sup",
            is_customer=False,
            is_supplier=True,
        )
        before = supplier.phone
        response = self.patch_party(supplier, {"phone": PHONE})
        self.assertEqual(response.status_code, 404)
        supplier.refresh_from_db()
        self.assertEqual(supplier.phone, before)

    def test_missing_store_is_checked_before_body(self):
        response = self.patch(
            {"unknown": 1},
            url=detail_url(999999, self.party.pk),
        )
        self.assertEqual(response.status_code, 404)

    def test_missing_party_is_checked_before_body(self):
        response = self.patch(
            {"unknown": 1},
            url=detail_url(self.store.pk, 999999),
        )
        self.assertEqual(response.status_code, 404)

    def test_permission_is_checked_before_body(self):
        response = self.patch({"unknown": 1}, self.member_client())
        self.assertEqual(response.status_code, 403)

    def test_put_and_delete_are_not_allowed(self):
        put = self.client.put(self.detail, {"name": "X"}, format="json")
        delete = self.client.delete(self.detail)
        self.assertEqual(put.status_code, 405)
        self.assertEqual(delete.status_code, 405)

    def test_multipart_is_rejected(self):
        response = self.client.patch(
            self.detail,
            {"name": "Bob"},
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)


class CustomerUpdateDataTests(CustomerUpdateBase):
    def test_only_sent_fields_change(self):
        party = make_party(self.store, "Bob", phone=PHONE, note="keep")
        response = self.patch_party(party, {"name": "Bobby"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["name"], "Bobby")
        party.refresh_from_db()
        self.assertEqual(party.name, "Bobby")
        self.assertEqual(party.phone, PHONE)
        self.assertEqual(party.note, "keep")

    def test_empty_body_changes_and_logs_nothing(self):
        response = self.patch({})
        self.assertEqual(response.status_code, 200)
        events = AuditLog.objects.filter(action__startswith="party.")
        self.assertEqual(events.count(), 0)

    def test_same_values_log_nothing(self):
        response = self.patch({"name": "Alice"})
        self.assertEqual(response.status_code, 200)
        events = AuditLog.objects.filter(action__startswith="party.")
        self.assertEqual(events.count(), 0)

    def test_update_log_has_field_names_only(self):
        response = self.patch({"phone": PHONE})
        self.assertEqual(response.status_code, 200)
        event = self.events("party.updated").get()
        self.assertEqual(event.metadata["fields"], ["phone"])
        self.assertEqual(event.actor_id, self.owner.pk)
        self.assertEqual(event.store_id, self.store.pk)
        self.assertEqual(event.target_id, str(self.party.pk))
        self.assertEqual(self.events("party.kind_changed").count(), 0)
        self.assertNotIn(PHONE, str(event.metadata))

    def test_unknown_field_is_rejected(self):
        response = self.patch({"bogus": 1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("bogus", details(response))

    def test_invalid_phone_is_rejected(self):
        response = self.patch({"phone": "abc"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("phone", details(response))
        self.party.refresh_from_db()
        self.assertNotEqual(self.party.phone, "abc")

    def test_tags_can_be_replaced(self):
        response = self.patch({"tags": ["wholesale"]})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["tags"], ["wholesale"])

    def test_person_can_get_a_birth_date(self):
        response = self.patch({"birth_date": "1990-05-01"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["birth_date"], "1990-05-01")

    def test_person_field_on_company_is_rejected(self):
        company = make_party(self.store, "Acme", kind="company")
        response = self.patch_party(company, {"birth_date": "1990-05-01"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("birth_date", details(response))

    def test_company_field_on_person_is_rejected(self):
        response = self.patch({"registration_number": "123456"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("registration_number", details(response))

    def test_company_can_get_a_legal_national_id(self):
        company = make_party(self.store, "Acme", kind="company")
        response = self.patch_party(
            company,
            {"legal_national_id": LEGAL_ID},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["legal_national_id"], LEGAL_ID)

    def test_duplicate_legal_national_id_is_rejected(self):
        make_party(
            self.store,
            "First",
            kind="company",
            legal_national_id=LEGAL_ID,
        )
        other = make_party(self.store, "Second", kind="company")
        response = self.patch_party(other, {"legal_national_id": LEGAL_ID})
        self.assertEqual(response.status_code, 400)
        self.assertIn("legal_national_id", details(response))


class CustomerKindChangeTests(CustomerUpdateBase):
    def make_person(self):
        return make_party(
            self.store,
            "Pat",
            national_id=NATIONAL_ID,
            birth_date=BIRTH,
        )

    def make_company(self):
        return make_party(
            self.store,
            "Acme",
            kind="company",
            registration_number="123456",
            legal_national_id=LEGAL_ID,
        )

    def test_person_becomes_company_and_person_fields_are_cleared(self):
        party = self.make_person()
        response = self.patch_party(
            party,
            {"kind": "company", "registration_number": "654321"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["kind"], "company")
        self.assertEqual(response.data["national_id"], "")
        self.assertIsNone(response.data["birth_date"])
        self.assertEqual(response.data["registration_number"], "654321")
        party.refresh_from_db()
        self.assertEqual(party.kind, "company")
        self.assertEqual(party.national_id, "")
        self.assertIsNone(party.birth_date)

    def test_new_kind_fields_are_optional(self):
        party = self.make_person()
        response = self.patch_party(party, {"kind": "company"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["registration_number"], "")
        self.assertEqual(response.data["legal_national_id"], "")

    def test_old_kind_field_with_kind_change_is_rejected(self):
        party = self.make_person()
        response = self.patch_party(
            party,
            {"kind": "company", "national_id": NATIONAL_ID},
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("national_id", details(response))
        party.refresh_from_db()
        self.assertEqual(party.kind, "person")
        self.assertEqual(party.national_id, NATIONAL_ID)

    def test_company_becomes_person_and_company_fields_are_cleared(self):
        party = self.make_company()
        response = self.patch_party(
            party,
            {"kind": "person", "birth_date": "1985-01-02"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["kind"], "person")
        self.assertEqual(response.data["registration_number"], "")
        self.assertEqual(response.data["legal_national_id"], "")
        self.assertEqual(response.data["birth_date"], "1985-01-02")

    def test_kind_change_log_has_field_names_only(self):
        party = self.make_person()
        response = self.patch_party(
            party,
            {"kind": "company", "registration_number": "654321"},
        )
        self.assertEqual(response.status_code, 200)
        meta = self.events("party.kind_changed").get().metadata
        self.assertEqual(meta["old_kind"], "person")
        self.assertEqual(meta["new_kind"], "company")
        self.assertEqual(
            sorted(meta["cleared_fields"]),
            ["birth_date", "national_id"],
        )
        for event in AuditLog.objects.filter(action__startswith="party."):
            text = str(event.metadata)
            self.assertNotIn(NATIONAL_ID, text)
            self.assertNotIn("1990", text)
            self.assertNotIn("654321", text)

    def test_kind_change_writes_both_events(self):
        party = self.make_person()
        self.patch_party(party, {"kind": "company"})
        self.assertEqual(self.events("party.updated").count(), 1)
        self.assertEqual(self.events("party.kind_changed").count(), 1)

    def test_same_kind_keeps_fields_and_logs_no_kind_change(self):
        party = self.make_person()
        response = self.patch_party(party, {"kind": "person"})
        self.assertEqual(response.status_code, 200)
        party.refresh_from_db()
        self.assertEqual(party.national_id, NATIONAL_ID)
        self.assertEqual(self.events("party.kind_changed").count(), 0)

    def test_invalid_kind_is_rejected(self):
        response = self.patch({"kind": "alien"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("kind", details(response))
        self.party.refresh_from_db()
        self.assertEqual(self.party.kind, "person")

    def test_update_permission_is_enough_to_change_kind(self):
        party = self.make_person()
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch_party(party, {"kind": "company"}, client)
        self.assertEqual(response.status_code, 200)


class CustomerRoleUpdateTests(CustomerUpdateBase):
    def make_both(self):
        return make_party(self.store, "Both", is_supplier=True)

    def test_adding_supplier_role_needs_supplier_update(self):
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch({"is_supplier": True}, client)
        self.assertEqual(response.status_code, 403)
        self.party.refresh_from_db()
        self.assertFalse(self.party.is_supplier)

    def test_adding_supplier_role_with_both_permissions(self):
        client = self.member_client(CUSTOMER_UPDATE, SUPPLIER_UPDATE)
        response = self.patch({"is_supplier": True}, client)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_supplier"])
        self.assertTrue(response.data["is_customer"])

    def test_owner_can_add_supplier_role(self):
        response = self.patch({"is_supplier": True})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data["is_supplier"])

    def test_unchanged_false_role_needs_no_extra_permission(self):
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch({"is_supplier": False}, client)
        self.assertEqual(response.status_code, 200)

    def test_unchanged_true_role_needs_no_extra_permission(self):
        party = self.make_both()
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch_party(
            party,
            {"is_supplier": True, "phone": PHONE},
            client,
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["phone"], PHONE)

    def test_removing_supplier_role_needs_supplier_update(self):
        party = self.make_both()
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch_party(party, {"is_supplier": False}, client)
        self.assertEqual(response.status_code, 403)
        party.refresh_from_db()
        self.assertTrue(party.is_supplier)

    def test_removing_supplier_role_with_both_permissions(self):
        party = self.make_both()
        client = self.member_client(CUSTOMER_UPDATE, SUPPLIER_UPDATE)
        response = self.patch_party(party, {"is_supplier": False}, client)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_supplier"])

    def test_last_role_cannot_be_removed(self):
        response = self.patch({"is_customer": False})
        self.assertEqual(response.status_code, 400)
        self.assertIn("is_customer", details(response))
        self.party.refresh_from_db()
        self.assertTrue(self.party.is_customer)

    def test_own_role_can_be_removed_when_other_role_stays(self):
        party = self.make_both()
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch_party(party, {"is_customer": False}, client)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data["is_customer"])
        self.assertTrue(response.data["is_supplier"])
        after = self.client.get(detail_url(self.store.pk, party.pk))
        self.assertEqual(after.status_code, 404)

    def test_role_must_be_a_real_boolean(self):
        for value in ("true", 1):
            with self.subTest(value=value):
                response = self.patch({"is_supplier": value})
                self.assertEqual(response.status_code, 400)
                self.assertIn("is_supplier", details(response))

    def test_body_error_comes_before_role_permission(self):
        client = self.member_client(CUSTOMER_UPDATE)
        response = self.patch({"is_supplier": True, "bogus": 1}, client)
        self.assertEqual(response.status_code, 400)