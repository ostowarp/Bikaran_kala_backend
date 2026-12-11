from django.test import TestCase

from apps.access.factories import make_store
from apps.parties import selectors

from .base import make_party

CUSTOMER = selectors.ROLE_CUSTOMER
SUPPLIER = selectors.ROLE_SUPPLIER
NATIONAL_ID = "1234567891"
LEGAL_ID = "10101234567"
ARIAN = "\u0622\u0631\u06cc\u0646"
WHOLESALE = "\u0639\u0645\u062f\u0647"
FA_DIGITS = "\u06f0\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9"


def persian_digits(text):
    return text.translate(str.maketrans("0123456789", FA_DIGITS))


class PartySelectorTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        _, cls.store = make_store()
        _, other_store = make_store()
        cls.ali = make_party(
            cls.store,
            "Ali",
            phone="09121234567",
            national_id=NATIONAL_ID,
            tags=["vip"],
        )
        cls.arian = make_party(
            cls.store,
            ARIAN,
            kind="company",
            is_customer=False,
            is_supplier=True,
            phone="02112345678",
            legal_national_id=LEGAL_ID,
            tags=[WHOLESALE],
        )
        cls.both = make_party(
            cls.store, "Both", is_supplier=True, is_active=False
        )
        cls.foreign = make_party(other_store, "Ali", is_supplier=True)

    def rows(self, role=CUSTOMER, **filters):
        return selectors.list_parties(self.store, role=role, **filters)

    def test_each_role_sees_only_its_own_rows(self):
        self.assertEqual(list(self.rows()), [self.ali, self.both])
        self.assertCountEqual(
            self.rows(SUPPLIER), [self.arian, self.both]
        )

    def test_other_store_never_appears(self):
        self.assertNotIn(self.foreign, self.rows(CUSTOMER))
        self.assertNotIn(self.foreign, self.rows(SUPPLIER))

    def test_search_name_ignores_case(self):
        self.assertEqual(list(self.rows(search="ali")), [self.ali])

    def test_search_normalizes_arabic_letters(self):
        word = "\u0622\u0631\u064a\u0646"
        self.assertEqual(
            list(self.rows(SUPPLIER, search=word)), [self.arian]
        )

    def test_search_phone_with_persian_digits(self):
        rows = self.rows(search=persian_digits("0912"))
        self.assertEqual(list(rows), [self.ali])
        rows = self.rows(SUPPLIER, search=persian_digits("0211"))
        self.assertEqual(list(rows), [self.arian])

    def test_search_national_and_legal_ids(self):
        rows = self.rows(search=persian_digits(NATIONAL_ID))
        self.assertEqual(list(rows), [self.ali])
        rows = self.rows(SUPPLIER, search=LEGAL_ID)
        self.assertEqual(list(rows), [self.arian])

    def test_all_words_must_match(self):
        self.assertEqual(
            list(self.rows(search="ali 0912")), [self.ali]
        )
        self.assertEqual(list(self.rows(search="ali 0211")), [])

    def test_blank_search_is_ignored(self):
        self.assertEqual(self.rows(search="   ").count(), 2)

    def test_kind_filter(self):
        rows = self.rows(SUPPLIER, kind="company")
        self.assertEqual(list(rows), [self.arian])

    def test_active_filter_in_both_directions(self):
        self.assertEqual(
            list(self.rows(is_active=False)), [self.both]
        )
        self.assertEqual(list(self.rows(is_active=True)), [self.ali])

    def test_tag_filter(self):
        rows = self.rows(SUPPLIER, tag=" " + WHOLESALE + " ")
        self.assertEqual(list(rows), [self.arian])
        self.assertEqual(list(self.rows(tag=WHOLESALE)), [])

    def test_filters_combine(self):
        rows = self.rows(
            SUPPLIER, search="0211", kind="company", is_active=True
        )
        self.assertEqual(list(rows), [self.arian])
        rows = self.rows(SUPPLIER, search="0211", kind="person")
        self.assertEqual(list(rows), [])

    def test_get_party_respects_store_and_role(self):
        get = selectors.get_party
        self.assertEqual(
            get(self.store, self.ali.pk, role=CUSTOMER), self.ali
        )
        self.assertIsNone(get(self.store, self.ali.pk, role=SUPPLIER))
        self.assertEqual(
            get(self.store, self.both.pk, role=SUPPLIER), self.both
        )
        self.assertIsNone(
            get(self.store, self.foreign.pk, role=SUPPLIER)
        )