from unittest.mock import patch

from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.parties import services
from apps.parties.models import Party

from .base import make_party

NATIONAL_ID = "1234567891"
LEGAL_ID = "10101234567"
ARIAN = "\u0622\u0631\u06cc\u0646"
WHOLESALE = "\u0639\u0645\u062f\u0647"


class PartyCreateTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        _, cls.other_store = make_store()

    def create(self, role="customer", **data):
        data.setdefault("kind", "person")
        data.setdefault("name", "Ali")
        return services.create_party(
            actor=self.owner, store=self.store, role=role, data=data
        )

    def events(self):
        return AuditLog.objects.filter(action__startswith="party.")

    def assert_rejected(self, field, role="customer", **data):
        before = Party.objects.count()
        with self.assertRaises(ValidationError) as caught:
            self.create(role, **data)
        self.assertIn(field, caught.exception.detail)
        self.assertEqual(Party.objects.count(), before)
        self.assertFalse(self.events().exists())

    def test_customer_defaults_and_log(self):
        with patch.object(
            services, "log_event", wraps=services.log_event
        ) as write:
            row = self.create(phone="09121234567")
        row.refresh_from_db()
        self.assertEqual((row.is_customer, row.is_supplier), (True, False))
        self.assertEqual(row.phone, "09121234567")
        write.assert_called_once_with(
            action="party.created",
            actor=self.owner,
            store=self.store,
            target=row,
            metadata={"kind": "person"},
        )
        event = self.events().get()
        self.assertEqual(event.store_id, self.store.pk)
        self.assertEqual(event.target_type, row._meta.label_lower)
        self.assertEqual(event.target_id, str(row.pk))

    def test_supplier_path_default_role_is_supplier_only(self):
        row = self.create("supplier")
        self.assertEqual((row.is_customer, row.is_supplier), (False, True))

    def test_supplier_can_also_be_a_customer(self):
        row = self.create(
            "supplier",
            kind="company",
            name=ARIAN,
            phone="02112345678",
            registration_number="123456",
            legal_national_id=LEGAL_ID,
            tags=[WHOLESALE],
            is_customer=True,
        )
        row.refresh_from_db()
        self.assertEqual((row.is_customer, row.is_supplier), (True, True))
        self.assertEqual(row.tags, [WHOLESALE])
        self.assertEqual(row.legal_national_id, LEGAL_ID)
        self.assertEqual(self.events().get().metadata, {"kind": "company"})

    def test_role_of_the_path_cannot_be_switched_off(self):
        self.assert_rejected(
            "is_supplier", "supplier", is_supplier=False, is_customer=True
        )
        self.assert_rejected(
            "is_customer", "customer", is_customer=False, is_supplier=True
        )

    def test_both_roles_off_is_rejected(self):
        self.assert_rejected("is_customer", is_customer=False)

    def test_role_must_be_boolean(self):
        self.assert_rejected("is_customer", is_customer="yes")
        self.assert_rejected("is_supplier", is_supplier="yes")

    def test_kind_and_name_are_required(self):
        for data, field in (
            ({"name": "Ali"}, "kind"),
            ({"kind": "other", "name": "Ali"}, "kind"),
            ({"kind": "person"}, "name"),
        ):
            with self.subTest(field=field, data=data):
                with self.assertRaises(ValidationError) as caught:
                    services.create_party(
                        actor=self.owner,
                        store=self.store,
                        role="customer",
                        data=data,
                    )
                self.assertIn(field, caught.exception.detail)
        self.assertFalse(Party.objects.exists())

    def test_field_of_the_other_kind_is_rejected(self):
        self.assert_rejected("registration_number", registration_number="1")
        self.assert_rejected("national_id", kind="company",
                             national_id=NATIONAL_ID)

    def test_all_field_errors_come_together(self):
        with self.assertRaises(ValidationError) as caught:
            self.create(phone="123", tags=["a", "A"])
        self.assertEqual(
            set(caught.exception.detail), {"phone", "tags"}
        )

    def test_unknown_field_is_a_programming_error(self):
        with self.assertRaises(ValueError):
            self.create(bogus="x")

    def test_duplicate_national_id_in_the_same_store(self):
        make_party(self.store, "Old", national_id=NATIONAL_ID)
        self.assert_rejected("national_id", national_id=NATIONAL_ID)

    def test_duplicate_legal_id_in_the_same_store(self):
        make_party(
            self.store, "Old", kind="company", legal_national_id=LEGAL_ID
        )
        self.assert_rejected(
            "legal_national_id",
            "supplier",
            kind="company",
            legal_national_id=LEGAL_ID,
        )

    def test_same_ids_are_fine_in_another_store_or_when_empty(self):
        make_party(self.other_store, "Old", national_id=NATIONAL_ID)
        self.create(national_id=NATIONAL_ID)
        self.create(name="No id 1")
        self.create(name="No id 2")
        self.assertEqual(Party.objects.filter(store=self.store).count(), 3)

    def test_database_constraint_gives_the_same_friendly_error(self):
        make_party(self.store, "Old", national_id=NATIONAL_ID)
        with patch.object(services, "_assert_unique"):
            with self.assertRaises(ValidationError) as caught:
                self.create(national_id=NATIONAL_ID)
        self.assertIn("national_id", caught.exception.detail)
        self.assertEqual(Party.objects.count(), 1)
        self.assertFalse(self.events().exists())

    def test_log_failure_rolls_the_row_back(self):
        with patch.object(
            services, "log_event", side_effect=RuntimeError
        ):
            with self.assertRaises(RuntimeError):
                self.create()
        self.assertFalse(Party.objects.exists())