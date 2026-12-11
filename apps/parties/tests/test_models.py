import datetime

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from apps.access.factories import make_store
from apps.parties.models import Party

from .base import make_party

NATIONAL_ID = "1234567891"
LEGAL_ID = "10101234567"
TEXT_FIELDS = (
    "phone",
    "note",
    "address",
    "province",
    "city",
    "postal_code",
    "email",
    "website",
    "national_id",
    "registration_number",
    "legal_national_id",
)


class PartyModelTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner, cls.store = make_store()
        _, cls.other_store = make_store()

    def assert_rejected(self, **fields):
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_party(self.store, **fields)

    def test_defaults(self):
        party = make_party(self.store)
        party.refresh_from_db()
        self.assertTrue(party.is_customer)
        self.assertFalse(party.is_supplier)
        self.assertTrue(party.is_active)
        self.assertEqual(party.tags, [])
        self.assertIsNone(party.birth_date)
        for field in TEXT_FIELDS:
            self.assertEqual(getattr(party, field), "", field)
        self.assertIsNotNone(party.created_at)
        self.assertIsNotNone(party.updated_at)

    def test_str_is_the_name(self):
        self.assertEqual(str(make_party(self.store, name="Ali")), "Ali")

    def test_store_has_parties(self):
        make_party(self.store)
        make_party(self.other_store)
        self.assertEqual(self.store.parties.count(), 1)

    def test_tags_round_trip(self):
        party = make_party(self.store, tags=["vip", "x y"])
        party.refresh_from_db()
        self.assertEqual(party.tags, ["vip", "x y"])

    def test_person_fields_round_trip(self):
        party = make_party(
            self.store,
            national_id=NATIONAL_ID,
            birth_date=datetime.date(2000, 3, 21),
        )
        party.refresh_from_db()
        self.assertEqual(party.national_id, NATIONAL_ID)
        self.assertEqual(party.birth_date, datetime.date(2000, 3, 21))

    def test_company_fields_round_trip(self):
        party = make_party(
            self.store,
            kind="company",
            registration_number="123456",
            legal_national_id=LEGAL_ID,
        )
        party.refresh_from_db()
        self.assertEqual(party.registration_number, "123456")
        self.assertEqual(party.legal_national_id, LEGAL_ID)

    def test_same_national_id_in_one_store_is_rejected(self):
        make_party(self.store, national_id=NATIONAL_ID)
        self.assert_rejected(national_id=NATIONAL_ID)
        self.assertEqual(Party.objects.count(), 1)

    def test_same_national_id_in_two_stores_is_allowed(self):
        make_party(self.store, national_id=NATIONAL_ID)
        make_party(self.other_store, national_id=NATIONAL_ID)
        self.assertEqual(Party.objects.count(), 2)

    def test_empty_national_id_can_repeat(self):
        make_party(self.store, name="A")
        make_party(self.store, name="B")
        self.assertEqual(Party.objects.count(), 2)

    def test_same_legal_national_id_in_one_store_is_rejected(self):
        make_party(self.store, kind="company", legal_national_id=LEGAL_ID)
        self.assert_rejected(kind="company", legal_national_id=LEGAL_ID)
        self.assertEqual(Party.objects.count(), 1)

    def test_same_legal_national_id_in_two_stores_is_allowed(self):
        make_party(self.store, kind="company", legal_national_id=LEGAL_ID)
        make_party(
            self.other_store, kind="company", legal_national_id=LEGAL_ID
        )
        self.assertEqual(Party.objects.count(), 2)

    def test_empty_legal_national_id_can_repeat(self):
        make_party(self.store, name="A", kind="company")
        make_party(self.store, name="B", kind="company")
        self.assertEqual(Party.objects.count(), 2)

    def test_at_least_one_role(self):
        self.assert_rejected(is_customer=False, is_supplier=False)
        self.assertEqual(Party.objects.count(), 0)

    def test_every_valid_role_mix_is_allowed(self):
        for customer, supplier in ((True, False), (False, True), (True, True)):
            with self.subTest(customer=customer, supplier=supplier):
                make_party(
                    self.store, is_customer=customer, is_supplier=supplier
                )
        self.assertEqual(Party.objects.count(), 3)

    def test_kind_must_be_known(self):
        self.assert_rejected(kind="x")
        self.assert_rejected(kind="")

    def test_person_cannot_hold_company_fields(self):
        self.assert_rejected(registration_number="1")
        self.assert_rejected(legal_national_id=LEGAL_ID)

    def test_company_cannot_hold_person_fields(self):
        self.assert_rejected(kind="company", national_id=NATIONAL_ID)
        self.assert_rejected(
            kind="company", birth_date=datetime.date(2000, 3, 21)
        )

    def test_ordering_is_name_then_id(self):
        b = make_party(self.store, name="B")
        a1 = make_party(self.store, name="A")
        a2 = make_party(self.store, name="A")
        ids = list(self.store.parties.values_list("pk", flat=True))
        self.assertEqual(ids, [a1.pk, a2.pk, b.pk])

    def test_store_with_parties_cannot_be_deleted(self):
        party = make_party(self.store)
        with self.assertRaises(ProtectedError):
            self.store.delete()
        self.assertTrue(Party.objects.filter(pk=party.pk).exists())