from django.test import SimpleTestCase

from apps.catalog.common.text import normalize_persian_text, split_search_terms


class NormalizePersianTextTests(SimpleTestCase):
    def test_arabic_yeh_becomes_persian(self):
        self.assertEqual(
            normalize_persian_text("\u0639\u0644\u064a"), "\u0639\u0644\u06cc"
        )

    def test_arabic_kaf_becomes_persian(self):
        self.assertEqual(
            normalize_persian_text("\u0643\u062a\u0627\u0628"),
            "\u06a9\u062a\u0627\u0628",
        )

    def test_alef_maksura_becomes_persian_yeh(self):
        self.assertEqual(
            normalize_persian_text("\u0645\u0648\u0633\u0649"),
            "\u0645\u0648\u0633\u06cc",
        )

    def test_extra_whitespace_is_collapsed(self):
        self.assertEqual(
            normalize_persian_text("  گوشی \t  سامسونگ\n"), "گوشی سامسونگ"
        )

    def test_none_and_blank_become_empty(self):
        self.assertEqual(normalize_persian_text(None), "")
        self.assertEqual(normalize_persian_text("   "), "")

    def test_half_space_and_digits_are_kept(self):
        self.assertEqual(normalize_persian_text("می\u200cرود"), "می\u200cرود")
        self.assertEqual(normalize_persian_text("۱۲۳"), "۱۲۳")
        self.assertEqual(normalize_persian_text("123"), "123")


class SplitSearchTermsTests(SimpleTestCase):
    def test_splits_and_normalizes_words(self):
        self.assertEqual(
            split_search_terms("  \u0643\u062a\u0627\u0628   \u0646\u0648 "),
            ["\u06a9\u062a\u0627\u0628", "\u0646\u0648"],
        )

    def test_empty_gives_empty_list(self):
        self.assertEqual(split_search_terms(None), [])
        self.assertEqual(split_search_terms("   "), [])