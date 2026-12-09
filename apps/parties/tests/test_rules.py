import datetime

from django.test import SimpleTestCase

from apps.parties import rules
from apps.parties.rules import PartyFieldErrors, PartyRuleError

NATIONAL_ID = "1234567891"
OTHER_NATIONAL_ID = "0013542419"
BAD_CHECKSUM = "1234567890"


class RuleTestCase(SimpleTestCase):
    def assertRuleError(self, func, *args, text=None):
        with self.assertRaises(PartyRuleError) as ctx:
            func(*args)
        if text is not None:
            self.assertIn(text, str(ctx.exception))


class NameTests(RuleTestCase):
    def test_fixes_arabic_letters_and_spaces(self):
        raw = "  \u0639\u0644\u064a   \u0643\u0631\u06cc\u0645\u06cc "
        expected = "\u0639\u0644\u06cc \u06a9\u0631\u06cc\u0645\u06cc"
        self.assertEqual(rules.clean_name(raw), expected)

    def test_empty_is_rejected(self):
        for raw in ("", "   "):
            self.assertRuleError(rules.clean_name, raw, text="نام")

    def test_length_limit(self):
        self.assertEqual(rules.clean_name("a" * 150), "a" * 150)
        self.assertRuleError(rules.clean_name, "a" * 151, text="150")

    def test_not_text(self):
        self.assertRuleError(rules.clean_name, None)
        self.assertRuleError(rules.clean_name, 5)


class PhoneTests(RuleTestCase):
    def test_blank_means_empty(self):
        self.assertEqual(rules.clean_phone(""), "")
        self.assertEqual(rules.clean_phone("   "), "")

    def test_mobile_and_landline(self):
        self.assertEqual(rules.clean_phone("09121234567"), "09121234567")
        self.assertEqual(rules.clean_phone("02112345678"), "02112345678")

    def test_persian_digits(self):
        self.assertEqual(
            rules.clean_phone("۰۲۱۱۲۳۴۵۶۷۸"), "02112345678"
        )

    def test_international_forms(self):
        raws = (
            "+989121234567",
            "00989121234567",
            "989121234567",
            "9121234567",
        )
        for raw in raws:
            self.assertEqual(rules.clean_phone(raw), "09121234567")

    def test_separators_are_removed(self):
        self.assertEqual(rules.clean_phone("021-1234 5678"), "02112345678")
        self.assertEqual(rules.clean_phone("(021) 12345678"), "02112345678")
        self.assertEqual(rules.clean_phone("+98 21 1234 5678"), "02112345678")

    def test_invalid_numbers(self):
        bad = (
            "0211234567",
            "021123456789",
            "12345678901",
            "0912abc4567",
            "+15551234567",
        )
        for raw in bad:
            self.assertRuleError(rules.clean_phone, raw, text="۱۱ رقم")

    def test_not_text(self):
        self.assertRuleError(rules.clean_phone, 9121234567)


class FreeTextTests(RuleTestCase):
    def test_note_keeps_new_lines(self):
        self.assertEqual(rules.clean_note("  a\nb  "), "a\nb")

    def test_note_limit(self):
        self.assertEqual(rules.clean_note("a" * 1000), "a" * 1000)
        self.assertRuleError(rules.clean_note, "a" * 1001, text="1000")

    def test_note_blank_and_not_text(self):
        self.assertEqual(rules.clean_note("   "), "")
        self.assertRuleError(rules.clean_note, None)

    def test_address_collapses_spaces(self):
        self.assertEqual(rules.clean_address(" a   b \n c "), "a b c")

    def test_address_limit(self):
        self.assertRuleError(rules.clean_address, "a" * 501, text="500")

    def test_province_and_city_fix_arabic_letters(self):
        raw = "\u062a\u0647\u0631\u0627\u0646  \u064a"
        expected = "\u062a\u0647\u0631\u0627\u0646 \u06cc"
        self.assertEqual(rules.clean_province(raw), expected)
        self.assertEqual(rules.clean_city(raw), expected)

    def test_province_and_city_limit(self):
        self.assertRuleError(rules.clean_province, "a" * 101, text="100")
        self.assertRuleError(rules.clean_city, "a" * 101, text="100")
        self.assertEqual(rules.clean_city(""), "")


class PostalCodeTests(RuleTestCase):
    def test_valid_forms(self):
        self.assertEqual(rules.clean_postal("1234567890"), "1234567890")
        self.assertEqual(rules.clean_postal("۱۲۳۴۵۶۷۸۹۰"), "1234567890")
        self.assertEqual(rules.clean_postal("12345-67890"), "1234567890")

    def test_blank_means_empty(self):
        self.assertEqual(rules.clean_postal(""), "")

    def test_invalid(self):
        for raw in ("12345", "abcdefghij", "12345678901"):
            self.assertRuleError(rules.clean_postal, raw, text="۱۰ رقم")

    def test_not_text(self):
        self.assertRuleError(rules.clean_postal, 1234567890)


class EmailTests(RuleTestCase):
    def test_lowercase_and_trim(self):
        self.assertEqual(
            rules.clean_email(" Info@Example.COM "), "info@example.com"
        )

    def test_blank_means_empty(self):
        self.assertEqual(rules.clean_email(""), "")

    def test_invalid(self):
        self.assertRuleError(rules.clean_email, "abc", text="ایمیل")
        self.assertRuleError(rules.clean_email, "a@b", text="ایمیل")

    def test_too_long(self):
        self.assertRuleError(rules.clean_email, "a" * 250 + "@x.com")

    def test_not_text(self):
        self.assertRuleError(rules.clean_email, None)


class WebsiteTests(RuleTestCase):
    def test_adds_https(self):
        self.assertEqual(
            rules.clean_website("example.ir"), "https://example.ir"
        )

    def test_keeps_scheme(self):
        self.assertEqual(
            rules.clean_website("http://example.ir/a"), "http://example.ir/a"
        )

    def test_blank_means_empty(self):
        self.assertEqual(rules.clean_website("  "), "")

    def test_invalid(self):
        for raw in ("ftp://example.ir", "not a site", "javascript:alert(1)"):
            self.assertRuleError(rules.clean_website, raw, text="وب‌سایت")

    def test_too_long(self):
        self.assertRuleError(
            rules.clean_website, "https://" + "a" * 200 + ".ir", text="200"
        )


class NationalIdTests(RuleTestCase):
    def test_valid(self):
        self.assertEqual(rules.clean_national_id(NATIONAL_ID), NATIONAL_ID)
        self.assertEqual(
            rules.clean_national_id(" " + OTHER_NATIONAL_ID + " "),
            OTHER_NATIONAL_ID,
        )

    def test_persian_digits(self):
        self.assertEqual(
            rules.clean_national_id("۱۲۳۴۵۶۷۸۹۱"), NATIONAL_ID
        )

    def test_blank_means_empty(self):
        self.assertEqual(rules.clean_national_id(""), "")

    def test_invalid(self):
        bad = (BAD_CHECKSUM, "1111111111", "123456789", "abcdefghij")
        for raw in bad:
            self.assertRuleError(rules.clean_national_id, raw, text="ملی")

    def test_not_text(self):
        self.assertRuleError(rules.clean_national_id, 1234567891)


class LegalNationalIdTests(RuleTestCase):
    def test_valid(self):
        self.assertEqual(
            rules.clean_legal_national_id("10101234567"), "10101234567"
        )
        self.assertEqual(
            rules.clean_legal_national_id("۱۰۱۰۱۲۳۴۵۶۷"), "10101234567"
        )

    def test_blank_means_empty(self):
        self.assertEqual(rules.clean_legal_national_id(""), "")

    def test_invalid(self):
        for raw in ("1010123456", "101012345678", "1010123456a"):
            self.assertRuleError(
                rules.clean_legal_national_id, raw, text="۱۱ رقم"
            )

    def test_not_text(self):
        self.assertRuleError(rules.clean_legal_national_id, 10101234567)


class RegistrationNumberTests(RuleTestCase):
    def test_trim_and_digits(self):
        self.assertEqual(rules.clean_registration_number(" 123456 "), "123456")
        self.assertEqual(rules.clean_registration_number("۱۲۳۴"), "1234")

    def test_blank_means_empty(self):
        self.assertEqual(rules.clean_registration_number(""), "")

    def test_limit(self):
        self.assertEqual(rules.clean_registration_number("1" * 30), "1" * 30)
        self.assertRuleError(
            rules.clean_registration_number, "1" * 31, text="30"
        )

    def test_not_text(self):
        self.assertRuleError(rules.clean_registration_number, 123)


class BirthDateTests(RuleTestCase):
    def test_past_date(self):
        value = datetime.date(2000, 3, 21)
        self.assertEqual(rules.clean_birth_date(value), value)

    def test_empty_values(self):
        self.assertIsNone(rules.clean_birth_date(None))
        self.assertIsNone(rules.clean_birth_date(""))

    def test_today_and_future_are_rejected(self):
        today = datetime.date(2024, 1, 1)
        self.assertRuleError(rules.clean_birth_date, today, today)
        self.assertRuleError(
            rules.clean_birth_date, datetime.date(2024, 1, 2), today
        )

    def test_yesterday_is_fine(self):
        today = datetime.date(2024, 1, 1)
        yesterday = today - datetime.timedelta(days=1)
        self.assertEqual(rules.clean_birth_date(yesterday, today), yesterday)

    def test_real_future_is_rejected(self):
        future = datetime.date.today() + datetime.timedelta(days=2)
        self.assertRuleError(rules.clean_birth_date, future, text="گذشته")

    def test_wrong_types(self):
        self.assertRuleError(rules.clean_birth_date, "2000-03-21")
        self.assertRuleError(
            rules.clean_birth_date, datetime.datetime(2000, 3, 21)
        )
        self.assertRuleError(rules.clean_birth_date, 20000321)


class TagsTests(RuleTestCase):
    def test_valid_and_order_kept(self):
        self.assertEqual(rules.clean_tags([" vip ", "x  y"]), ["vip", "x y"])

    def test_empty_list(self):
        self.assertEqual(rules.clean_tags([]), [])

    def test_not_a_list(self):
        self.assertRuleError(rules.clean_tags, "vip", text="فهرست")
        self.assertRuleError(rules.clean_tags, None)

    def test_count_limit(self):
        ok = [f"t{i}" for i in range(10)]
        self.assertEqual(rules.clean_tags(ok), ok)
        self.assertRuleError(rules.clean_tags, ok + ["t10"], text="10")

    def test_length_limit(self):
        self.assertEqual(rules.clean_tags(["a" * 32]), ["a" * 32])
        self.assertRuleError(rules.clean_tags, ["a" * 33], text="32")

    def test_duplicates(self):
        self.assertRuleError(rules.clean_tags, ["a", "a"], text="تکراری")
        self.assertRuleError(rules.clean_tags, ["A", "a"], text="تکراری")
        self.assertRuleError(rules.clean_tags, ["a b", "a  b"], text="تکراری")

    def test_empty_tag_and_wrong_item(self):
        self.assertRuleError(rules.clean_tags, ["a", "  "], text="خالی")
        self.assertRuleError(rules.clean_tags, ["a", 5])


class KindAndRolesTests(RuleTestCase):
    def test_kind(self):
        self.assertEqual(rules.clean_kind("person"), "person")
        self.assertEqual(rules.clean_kind("company"), "company")
        for raw in ("", "Person", None, 1):
            self.assertRuleError(rules.clean_kind, raw)

    def test_roles_ok(self):
        self.assertEqual(rules.clean_roles(True, False), (True, False))
        self.assertEqual(rules.clean_roles(False, True), (False, True))
        self.assertEqual(rules.clean_roles(True, True), (True, True))

    def test_at_least_one_role(self):
        self.assertRuleError(rules.clean_roles, False, False, text="حداقل")

    def test_roles_must_be_bool(self):
        self.assertRuleError(rules.clean_roles, 1, True)
        self.assertRuleError(rules.clean_roles, True, None)


class KindFieldsTests(RuleTestCase):
    def test_specific_fields(self):
        self.assertEqual(
            rules.specific_fields("person"), ("national_id", "birth_date")
        )
        self.assertEqual(
            rules.specific_fields("company"),
            ("registration_number", "legal_national_id"),
        )

    def test_fields_of_kind(self):
        person = rules.fields_of_kind("person")
        company = rules.fields_of_kind("company")
        self.assertIn("name", person)
        self.assertIn("national_id", person)
        self.assertNotIn("legal_national_id", person)
        self.assertIn("name", company)
        self.assertIn("legal_national_id", company)
        self.assertNotIn("birth_date", company)

    def test_fields_to_clear(self):
        self.assertEqual(rules.fields_to_clear("person", "person"), ())
        self.assertEqual(
            rules.fields_to_clear("person", "company"),
            ("national_id", "birth_date"),
        )
        self.assertEqual(
            rules.fields_to_clear("company", "person"),
            ("registration_number", "legal_national_id"),
        )

    def test_fields_to_clear_bad_kind(self):
        self.assertRuleError(rules.fields_to_clear, "person", "x")

    def test_empty_values_cover_every_specific_field(self):
        every = rules.PERSON_ONLY_FIELDS + rules.COMPANY_ONLY_FIELDS
        self.assertEqual(set(rules.EMPTY_VALUES), set(every))

    def test_every_field_has_a_cleaner(self):
        every = rules.COMMON_FIELDS + rules.PERSON_ONLY_FIELDS
        every += rules.COMPANY_ONLY_FIELDS
        self.assertEqual(set(rules.CLEANERS), set(every))


class CleanValuesTests(RuleTestCase):
    def test_person_values(self):
        cleaned = rules.clean_values(
            "person",
            {
                "name": " Ali ",
                "phone": "۰۹۱۲۱۲۳۴۵۶۷",
                "national_id": NATIONAL_ID,
                "birth_date": datetime.date(2000, 3, 21),
                "tags": ["vip"],
            },
        )
        self.assertEqual(
            cleaned,
            {
                "name": "Ali",
                "phone": "09121234567",
                "national_id": NATIONAL_ID,
                "birth_date": datetime.date(2000, 3, 21),
                "tags": ["vip"],
            },
        )

    def test_company_values(self):
        cleaned = rules.clean_values(
            "company",
            {
                "name": "Arian",
                "registration_number": "123456",
                "legal_national_id": "10101234567",
            },
        )
        self.assertEqual(cleaned["registration_number"], "123456")
        self.assertEqual(cleaned["legal_national_id"], "10101234567")

    def test_only_given_fields_are_returned(self):
        cleaned = rules.clean_values("person", {"phone": "09121234567"})
        self.assertEqual(cleaned, {"phone": "09121234567"})
        self.assertEqual(rules.clean_values("person", {}), {})

    def test_company_rejects_person_field(self):
        with self.assertRaises(PartyFieldErrors) as ctx:
            rules.clean_values("company", {"national_id": NATIONAL_ID})
        self.assertEqual(
            ctx.exception.errors,
            {"national_id": ["این فیلد فقط برای شخص است."]},
        )

    def test_person_rejects_company_fields(self):
        with self.assertRaises(PartyFieldErrors) as ctx:
            rules.clean_values(
                "person",
                {"registration_number": "1", "legal_national_id": "2"},
            )
        self.assertEqual(
            set(ctx.exception.errors),
            {"registration_number", "legal_national_id"},
        )
        self.assertIn("شرکت", ctx.exception.errors["legal_national_id"][0])

    def test_all_errors_are_collected(self):
        with self.assertRaises(PartyFieldErrors) as ctx:
            rules.clean_values(
                "person",
                {"name": "", "phone": "12", "email": "x", "note": "ok"},
            )
        self.assertEqual(set(ctx.exception.errors), {"name", "phone", "email"})

    def test_unknown_field_is_a_programming_error(self):
        with self.assertRaises(ValueError) as ctx:
            rules.clean_values("person", {"balance": 5})
        self.assertNotIsInstance(ctx.exception, PartyRuleError)

    def test_bad_kind(self):
        self.assertRuleError(rules.clean_values, "x", {})
