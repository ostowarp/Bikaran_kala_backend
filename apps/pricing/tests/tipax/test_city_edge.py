"""Edge cases of the Tipax city matching (spaces, empty titles)."""

from apps.pricing.shipping.tipax.city_selectors import resolve_tipax_city
from apps.pricing.shipping.tipax.errors import TipaxCityNotFoundError

from .city_base import FARS, TEHRAN, CityTestBase

BANDAR_ABBAS = "\u0628\u0646\u062f\u0631 \u0639\u0628\u0627\u0633"


class EdgeTests(CityTestBase):
    def test_a_title_with_a_space_matches_by_the_search_title(self):
        self.add_city(23, BANDAR_ABBAS, 2)
        spaced = resolve_tipax_city(FARS, BANDAR_ABBAS)
        joined = resolve_tipax_city(FARS, BANDAR_ABBAS.replace(" ", ""))
        self.assertEqual(spaced.tipax_id, 23)
        self.assertEqual(joined.tipax_id, 23)

    def test_empty_titles_in_the_cache_never_match(self):
        self.add_state(3, "")
        self.add_city(31, "", 3)
        pairs = (("", ""), (" ", " "), ("", TEHRAN), (TEHRAN, ""))
        for province, city in pairs:
            with self.subTest(province=province, city=city):
                with self.assertRaises(TipaxCityNotFoundError):
                    resolve_tipax_city(province, city)