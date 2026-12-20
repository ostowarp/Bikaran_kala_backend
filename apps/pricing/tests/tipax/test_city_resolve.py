"""Matching a province and a city text to a cached Tipax city."""

from apps.pricing.models import TipaxCity, TipaxSettings, TipaxState
from apps.pricing.shipping.tipax.city_selectors import resolve_tipax_city
from apps.pricing.shipping.tipax.errors import (
    TipaxCityAmbiguousError,
    TipaxCityNotFoundError,
    TipaxLocationsNotSyncedError,
)

from .city_base import (
    FARS,
    SHIRAZ,
    SHIRAZ_ARABIC,
    STATE_PREFIX,
    TEHRAN,
    CityTestBase,
)
from .db_base import make_settings


class ResolveTests(CityTestBase):
    def assert_not_found(self, province, city):
        with self.assertRaises(TipaxCityNotFoundError):
            resolve_tipax_city(province, city)

    def test_match(self):
        row = resolve_tipax_city(TEHRAN, TEHRAN)
        self.assertEqual(row.tipax_id, 11)
        self.assertEqual(row.title, TEHRAN)

    def test_the_province_decides_which_city(self):
        self.assertEqual(resolve_tipax_city(FARS, TEHRAN).tipax_id, 22)
        self.assertEqual(resolve_tipax_city(FARS, SHIRAZ).tipax_id, 21)
        self.assert_not_found(TEHRAN, SHIRAZ)

    def test_unknown_province_or_city(self):
        self.assert_not_found("Nowhere", TEHRAN)
        self.assert_not_found(TEHRAN, "Nowhere")

    def test_a_city_title_is_not_a_province(self):
        self.assert_not_found(SHIRAZ, SHIRAZ)

    def test_arabic_letters_and_spaces_are_ignored(self):
        row = resolve_tipax_city(" " + FARS + "\u200c ", SHIRAZ_ARABIC)
        self.assertEqual(row.tipax_id, 21)

    def test_province_prefix_is_not_removed(self):
        self.assert_not_found(STATE_PREFIX + TEHRAN, TEHRAN)

    def test_empty_text_is_not_found(self):
        pairs = (
            ("", TEHRAN),
            (TEHRAN, ""),
            (None, TEHRAN),
            (TEHRAN, None),
            ("  ", " \u200c "),
        )
        for province, city in pairs:
            with self.subTest(province=province, city=city):
                self.assert_not_found(province, city)

    def test_city_without_a_state_never_matches(self):
        self.assert_not_found(TEHRAN, "RW city")
        self.assert_not_found("", "RW city")
        self.assert_not_found(None, "RW city")

    def test_two_cities_with_one_name_in_a_state(self):
        self.add_city(13, TEHRAN, 1)
        with self.assertRaises(TipaxCityAmbiguousError):
            resolve_tipax_city(TEHRAN, TEHRAN)

    def test_two_states_with_one_name_and_both_have_the_city(self):
        self.add_state(3, TEHRAN)
        self.add_city(31, TEHRAN, 3)
        with self.assertRaises(TipaxCityAmbiguousError):
            resolve_tipax_city(TEHRAN, TEHRAN)

    def test_two_states_with_one_name_and_one_has_the_city(self):
        self.add_state(3, TEHRAN)
        self.assertEqual(resolve_tipax_city(TEHRAN, TEHRAN).tipax_id, 11)
        self.add_city(32, SHIRAZ, 3)
        self.assertEqual(resolve_tipax_city(TEHRAN, SHIRAZ).tipax_id, 32)


class NotSyncedTests(CityTestBase):
    def assert_not_synced(self):
        with self.assertRaises(TipaxLocationsNotSyncedError):
            resolve_tipax_city(TEHRAN, TEHRAN)

    def test_no_settings_row(self):
        TipaxSettings.objects.all().delete()
        self.assert_not_synced()

    def test_never_synced(self):
        TipaxSettings.objects.filter(pk=1).update(synced_at=None)
        self.assert_not_synced()

    def test_address_changed_after_the_sync(self):
        make_settings(api_base_url="https://new.example")
        self.assert_not_synced()

    def test_no_states(self):
        TipaxState.objects.all().delete()
        self.assert_not_synced()

    def test_no_cities(self):
        TipaxCity.objects.all().delete()
        self.assert_not_synced()