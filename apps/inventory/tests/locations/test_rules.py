from django.test import SimpleTestCase

from apps.inventory.locations import rules
from apps.inventory.locations.rules import LocationRuleError

# Non-ASCII samples are written as escapes so the file stays plain ASCII.
PERSIAN_LETTER = "\u0622"
PERSIAN_DIGIT = "\u06f1"
ARABIC_DIGIT = "\u0661"
SHARP_S = "\u00df"
DOTLESS_I = "\u0131"


class CleanCodeTests(SimpleTestCase):
    def test_code_is_trimmed_and_uppercased(self):
        self.assertEqual(rules.clean_code("  a-03-2-b "), "A-03-2-B")

    def test_leading_zeros_stay_in_the_code(self):
        self.assertEqual(rules.clean_code("a-003"), "A-003")

    def test_underscore_and_double_dash_are_allowed(self):
        for value in ["A_1", "A--B", "1", "A-1"]:
            with self.subTest(value=value):
                self.assertEqual(rules.clean_code(value), value)

    def test_32_chars_is_ok(self):
        self.assertEqual(rules.clean_code("a" * 32), "A" * 32)

    def test_33_chars_is_rejected(self):
        with self.assertRaises(LocationRuleError):
            rules.clean_code("a" * 33)

    def test_bad_values_are_rejected(self):
        values = [
            "",
            "   ",
            "A 03",
            "A\n03",
            "-A",
            "A-",
            "_A",
            "A_",
            "A/B",
            "A.B",
            PERSIAN_LETTER + "1",
            "A" + PERSIAN_DIGIT,
            "A" + ARABIC_DIGIT,
            SHARP_S,
            DOTLESS_I,
            None,
            5,
        ]
        for value in values:
            with self.subTest(value=value):
                with self.assertRaises(LocationRuleError):
                    rules.clean_code(value)


class MakeCodeKeyTests(SimpleTestCase):
    def test_leading_zeros_of_number_parts_are_dropped(self):
        table = {
            "A-03-2-B": "A-3-2-B",
            "A-003-02-B": "A-3-2-B",
            "A-0": "A-0",
            "A-00": "A-0",
            "B02": "B02",
            "A_03": "A_03",
            "a-03": "A-3",
            "007": "7",
        }
        for code, key in table.items():
            with self.subTest(code=code):
                self.assertEqual(rules.make_code_key(code), key)

    def test_spellings_of_one_place_share_one_key(self):
        keys = {rules.make_code_key(v) for v in ["A-03", "a-3", "A-003"]}
        self.assertEqual(keys, {"A-3"})

    def test_invalid_code_is_rejected(self):
        with self.assertRaises(LocationRuleError):
            rules.make_code_key("A 03")


class CleanPrefixTests(SimpleTestCase):
    def test_prefix_ends_with_a_dash(self):
        self.assertEqual(rules.clean_prefix("a-03"), "A-3-")
        self.assertEqual(rules.clean_prefix("A-003-2"), "A-3-2-")

    def test_prefix_does_not_match_a_longer_number(self):
        prefix = rules.clean_prefix("A-3")
        self.assertTrue("A-3-2-B".startswith(prefix))
        self.assertFalse("A-30-2-B".startswith(prefix))

    def test_invalid_prefix_is_rejected(self):
        for value in ["", "A-", "A 03"]:
            with self.subTest(value=value):
                with self.assertRaises(LocationRuleError):
                    rules.clean_prefix(value)