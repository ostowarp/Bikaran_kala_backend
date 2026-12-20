"""Match place names to the cached Tipax cities (read only).

The province and the city of a store or a warehouse are free text. A
pair matches a Tipax city when the normalized province equals the
normalized title of a Tipax state and the normalized city equals the
title of a city of a state with that title. Words such as the province
prefix are not removed. A city without a state never matches.

The cache is read once into a CityIndex, so the report needs no query
for each row.
"""

from apps.inventory.models import Warehouse
from apps.pricing.models import TipaxCity, TipaxState
from apps.stores.models import Store

from .errors import (
    TipaxCityAmbiguousError,
    TipaxCityNotFoundError,
    TipaxLocationsNotSyncedError,
)
from .normalize import normalize_title
from .settings_selectors import get_tipax_settings

SOURCE_STORE = "store"
SOURCE_WAREHOUSE = "warehouse"
SOURCES = (SOURCE_STORE, SOURCE_WAREHOUSE)
MATCHED = "matched"
NOT_FOUND = "not_found"
AMBIGUOUS = "ambiguous"
STATUSES = (MATCHED, NOT_FOUND, AMBIGUOUS)


class CityIndex:
    """States and cities of the cache, grouped for a fast lookup."""

    def __init__(self, states, cities):
        self.state_ids = {}
        for tipax_id, search_title in states:
            self.state_ids.setdefault(search_title, []).append(tipax_id)
        self.cities = {}
        for city in cities:
            if city.tipax_state_id is None:
                continue
            key = (city.tipax_state_id, city.search_title)
            self.cities.setdefault(key, []).append(city)

    def find(self, province_text, city_text):
        """Return every matching city (a list, maybe empty)."""
        province = normalize_title(province_text)
        city = normalize_title(city_text)
        if not province or not city:
            return []
        found = []
        for state_id in self.state_ids.get(province, []):
            found.extend(self.cities.get((state_id, city), []))
        return found


def load_city_index():
    """Read the cache once. It must be ready and not empty."""
    if not get_tipax_settings()["cache_is_current"]:
        raise TipaxLocationsNotSyncedError()
    states = list(TipaxState.objects.values_list("tipax_id", "search_title"))
    cities = list(TipaxCity.objects.all())
    if not states or not cities:
        raise TipaxLocationsNotSyncedError()
    return CityIndex(states, cities)


def match_in_index(index, province_text, city_text):
    """Return the one matching TipaxCity or raise a 400 error."""
    found = index.find(province_text, city_text)
    if not found:
        raise TipaxCityNotFoundError()
    if len(found) > 1:
        raise TipaxCityAmbiguousError()
    return found[0]


def resolve_tipax_city(province_text, city_text):
    """Return the TipaxCity of a province and a city text."""
    return match_in_index(load_city_index(), province_text, city_text)


def _row(source, row_id, store_id, province, city, index):
    found = None
    status = MATCHED
    try:
        found = match_in_index(index, province, city)
    except TipaxCityNotFoundError:
        status = NOT_FOUND
    except TipaxCityAmbiguousError:
        status = AMBIGUOUS
    return {
        "source": source,
        "id": row_id,
        "store_id": store_id,
        "province": province,
        "city": city,
        "status": status,
        "tipax_city_id": None if found is None else found.tipax_id,
        "tipax_city_title": None if found is None else found.title,
    }


def build_city_report(*, source=None, status=None):
    """Return one dict for every store and warehouse (stores first)."""
    index = load_city_index()
    rows = []
    if source in (None, SOURCE_STORE):
        stores = Store.objects.order_by("id")
        for pk, province, city in stores.values_list(
            "id", "province", "city"
        ):
            rows.append(_row(SOURCE_STORE, pk, pk, province, city, index))
    if source in (None, SOURCE_WAREHOUSE):
        warehouses = Warehouse.objects.order_by("id")
        for pk, store_id, province, city in warehouses.values_list(
            "id", "store_id", "province", "city"
        ):
            rows.append(
                _row(SOURCE_WAREHOUSE, pk, store_id, province, city, index)
            )
    if status is not None:
        rows = [row for row in rows if row["status"] == status]
    return rows