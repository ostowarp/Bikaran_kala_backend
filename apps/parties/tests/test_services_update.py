import datetime
from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.parties import services

from .base import make_party

NATIONAL_ID = "1234567891"
NATIONAL_ID_2 = "0499370899"
LEGAL_ID = "10101234567"
PHONE = "09121234567"


class PartyUpdateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.person = make_party(
            cls.store,
            "Ali",
            phone=PHONE,
            national_id=NATIONAL_ID,
            birth_date=datetime.date(1990, 1, 1),
        )
        cls.company = make_party(
            cls.store,
            "Acme",
            kind="company",
            registration_number="123456",
            legal_national_id=LEGAL_ID,
        )

    def update(self, party, **data):
        return services.update_party(
            actor=self.owner, party=party, data=data
        )

    def events(self):
        return AuditLog.objects.filter(action__startswith="party.")

    def metadata(self, action):
        return self.events().get(action=action).metadata

    def assert_rejected(self, party, field, **data):
        with self.assertRaises(ValidationError) as caught:
            self.update(party, **data)
        self.assertIn(field, caught.exception.detail)
        self.assertFalse(self.events().exists())
        before = type(party).objects.get(pk=party.pk)
        self.assertEqual(before.kind, party.kind)
        self.assertEqual(before.name, party.name)
        self.assertEqual(before.is_supplier, party.is_supplier)

    def test_only_given_fields_change_and_only_names_are_logged(self):
        row = self.update(self.person, name="Reza", phone="09351234567")
        row.refresh_from_db()
        self.assertEqual((row.name, row.phone), ("Reza", "09351234567"))
        self.assertEqual(row.national_id, NATIONAL_ID)
        self.assertEqual(
            self.metadata("party.updated"), {"fields": ["name", "phone"]}
        )
        self.assertFalse(
            self.events().filter(action="party.kind_changed").exists()
        )

    def test_log_call_shape(self):
        with patch.object(
            services, "log_event", wraps=services.log_event
        ) as write:
            row = self.update(self.person, name="Reza")
        write.assert_called_once_with(
            action="party.updated",
            actor=self.owner,
            store=self.store,
            target=row,
            metadata={"fields": ["name"]},
        )

    def test_same_values_do_nothing(self):
        row = self.update(self.person, name="Ali", phone=PHONE)
        self.assertEqual(row.updated_at, self.person.updated_at)
        self.assertFalse(self.events().exists())

    def test_kind_change_clears_old_fields_and_logs_names_only(self):
        row = self.update(
            self.person,
            kind="company",
            name="Arian",
            registration_number="123456",
        )
        row.refresh_from_db()
        self.assertEqual(row.kind, "company")
        self.assertEqual((row.national_id, row.birth_date), ("", None))
        self.assertEqual(row.registration_number, "123456")
        self.assertEqual(row.phone, PHONE)
        self.assertEqual(
            self.metadata("party.updated"),
            {"fields": ["kind", "name", "registration_number"]},
        )
        self.assertEqual(
            self.metadata("party.kind_changed"),
            {
                "old_kind": "person",
                "new_kind": "company",
                "cleared_fields": ["national_id", "birth_date"],
            },
        )

    def test_logs_never_contain_values(self):
        self.update(self.person, kind="company", name="Arian")
        text = str([event.metadata for event in self.events()])
        for secret in (NATIONAL_ID, "1990", PHONE, "Arian"):
            self.assertNotIn(secret, text)

    def test_only_filled_fields_are_listed_as_cleared(self):
        party = make_party(
            self.store, "Sara", national_id=NATIONAL_ID_2
        )
        self.update(party, kind="company")
        self.assertEqual(
            self.metadata("party.kind_changed")["cleared_fields"],
            ["national_id"],
        )

    def test_company_to_person_with_new_person_fields(self):
        row = self.update(
            self.company, kind="person", national_id=NATIONAL_ID_2
        )
        row.refresh_from_db()
        self.assertEqual(row.kind, "person")
        self.assertEqual(row.national_id, NATIONAL_ID_2)
        self.assertEqual(
            (row.registration_number, row.legal_national_id), ("", "")
        )
        self.assertEqual(
            self.metadata("party.kind_changed")["cleared_fields"],
            ["registration_number", "legal_national_id"],
        )

    def test_old_kind_field_together_with_kind_change_is_rejected(self):
        self.assert_rejected(
            self.person, "national_id", kind="company",
            national_id=NATIONAL_ID,
        )

    def test_field_of_the_other_kind_without_change_is_rejected(self):
        self.assert_rejected(
            self.person, "legal_national_id", legal_national_id=LEGAL_ID
        )

    def test_invalid_kind_and_value_are_rejected(self):
        self.assert_rejected(self.person, "kind", kind="other")
        self.assert_rejected(self.person, "phone", phone="123")

    def test_add_the_second_role(self):
        row = self.update(self.person, is_supplier=True)
        self.assertEqual((row.is_customer, row.is_supplier), (True, True))
        self.assertEqual(
            self.metadata("party.updated"), {"fields": ["is_supplier"]}
        )

    def test_drop_one_of_two_roles(self):
        both = make_party(self.store, "Both", is_supplier=True)
        row = self.update(both, is_customer=False)
        self.assertEqual((row.is_customer, row.is_supplier), (False, True))

    def test_last_role_cannot_be_dropped(self):
        self.assert_rejected(self.person, "is_customer", is_customer=False)

    def test_role_must_be_boolean(self):
        self.assert_rejected(self.person, "is_supplier", is_supplier="x")

    def test_duplicate_national_id_is_rejected(self):
        make_party(self.store, "Other", national_id=NATIONAL_ID_2)
        self.assert_rejected(
            self.person, "national_id", national_id=NATIONAL_ID_2
        )

    def test_duplicate_legal_id_is_rejected(self):
        other = make_party(
            self.store,
            "Other",
            kind="company",
            legal_national_id="10101234568",
        )
        self.assert_rejected(
            other, "legal_national_id", legal_national_id=LEGAL_ID
        )

    def test_own_id_is_not_a_duplicate(self):
        row = self.update(self.person, national_id=NATIONAL_ID, name="R")
        self.assertEqual(row.national_id, NATIONAL_ID)

    def test_database_constraint_gives_the_same_friendly_error(self):
        make_party(self.store, "Other", national_id=NATIONAL_ID_2)
        with patch.object(services, "_assert_unique"):
            with self.assertRaises(ValidationError) as caught:
                self.update(self.person, national_id=NATIONAL_ID_2)
        self.assertIn("national_id", caught.exception.detail)
        self.person.refresh_from_db()
        self.assertEqual(self.person.national_id, NATIONAL_ID)
        self.assertFalse(self.events().exists())

    def test_log_failure_rolls_the_change_back(self):
        with patch.object(
            services, "log_event", side_effect=RuntimeError
        ):
            with self.assertRaises(RuntimeError):
                self.update(self.person, name="Reza")
        self.person.refresh_from_db()
        self.assertEqual(self.person.name, "Ali")


class PartyActiveTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        cls.party = make_party(cls.store, "Ali")

    def set_active(self, value):
        return services.set_party_active(
            actor=self.owner, party=self.party, is_active=value
        )

    def events(self):
        return AuditLog.objects.filter(action__startswith="party.")

    def test_deactivate_then_activate_each_log_once(self):
        row = self.set_active(False)
        self.assertFalse(row.is_active)
        row = self.set_active(True)
        self.assertTrue(row.is_active)
        self.assertEqual(
            list(self.events().order_by("id").values_list(
                "action", flat=True)),
            ["party.deactivated", "party.activated"],
        )

    def test_repeating_the_same_state_does_nothing(self):
        row = self.set_active(True)
        self.assertEqual(row.updated_at, self.party.updated_at)
        self.assertFalse(self.events().exists())
        self.set_active(False)
        self.set_active(False)
        self.assertEqual(self.events().count(), 1)

    def test_log_call_shape(self):
        with patch.object(
            services, "log_event", wraps=services.log_event
        ) as write:
            row = self.set_active(False)
        write.assert_called_once_with(
            action="party.deactivated",
            actor=self.owner,
            store=self.store,
            target=row,
            metadata=None,
        )

    def test_value_must_be_boolean(self):
        with self.assertRaises(ValidationError) as caught:
            self.set_active("false")
        self.assertIn("is_active", caught.exception.detail)
        self.assertFalse(self.events().exists())

    def test_log_failure_rolls_back(self):
        with patch.object(
            services, "log_event", side_effect=RuntimeError
        ):
            with self.assertRaises(RuntimeError):
                self.set_active(False)
        self.party.refresh_from_db()
        self.assertTrue(self.party.is_active)