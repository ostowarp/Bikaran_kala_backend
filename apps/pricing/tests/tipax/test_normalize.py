"""Tests for normalize_title."""

from django.test import SimpleTestCase

from apps.pricing.shipping.tipax.normalize import normalize_title

KARAJ = "\u06a9\u0631\u062c"
BANDAR = "\u0628\u0646\u062f\u0631"
ABBAS = "\u0639\u0628\u0627\u0633"
TEHRAN = "\u062a\u0647\u0631\u0627\u0646"
PROVINCE = "\u0627\u0633\u062a\u0627\u0646"


class NormalizeTitleTests(SimpleTestCase):
    def test_arabic_kaf_becomes_persian(self):
        self.assertEqual(normalize_title("\u0643\u0631\u062c"), KARAJ)

    def test_arabic_yeh_becomes_persian(self):
        self.assertEqual(normalize_title("\u064a"), "\u06cc")

    def test_spaces_are_removed(self):
        self.assertEqual(
            normalize_title(BANDAR + " " + ABBAS), BANDAR + ABBAS
        )

    def test_other_white_space_is_removed(self):
        text = KARAJ + "\t\n\u00a0" + KARAJ
        self.assertEqual(normalize_title(text), KARAJ + KARAJ)

    def test_zero_width_non_joiner_is_removed(self):
        self.assertEqual(
            normalize_title(BANDAR + "\u200c" + ABBAS), BANDAR + ABBAS
        )

    def test_tatweel_is_removed(self):
        text = "\u06a9\u0640\u0631\u062c"
        self.assertEqual(normalize_title(text), KARAJ)

    def test_diacritics_are_removed(self):
        text = "\u06a9\u064e\u0631\u0652\u062c"
        self.assertEqual(normalize_title(text), KARAJ)

    def test_province_prefix_is_kept(self):
        result = normalize_title(PROVINCE + " " + TEHRAN)
        self.assertEqual(result, PROVINCE + TEHRAN)
        self.assertNotEqual(result, TEHRAN)

    def test_two_spellings_are_equal(self):
        self.assertEqual(
            normalize_title(BANDAR + " " + ABBAS),
            normalize_title(BANDAR + "\u200c" + ABBAS),
        )

    def test_empty_and_none_give_empty_string(self):
        self.assertEqual(normalize_title(None), "")
        self.assertEqual(normalize_title(""), "")
        self.assertEqual(normalize_title("  \u200c "), "")

    def test_latin_letters_are_kept(self):
        self.assertEqual(normalize_title("RW city"), "RWcity")

    def test_result_is_stable(self):
        once = normalize_title("\u0643 \u064a\u0640\u064e")
        self.assertEqual(normalize_title(once), once)