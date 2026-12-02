import re

MAX_NAME_LENGTH = 100
MAX_WAREHOUSES_PER_STORE = 20
MAX_CENTRAL_WAREHOUSES = 50

_SPACES = re.compile(r"\s+")


def clean_warehouse_name(value):
    """Trim the edges and turn any run of spaces into one space.

    Zero-width non-joiner (used in Persian words) is kept.
    Returns an empty string when nothing is left.
    """
    return _SPACES.sub(" ", str(value or "")).strip()


def max_warehouses_for(store):
    """store is a Store, or None for the platform's central warehouses."""
    if store is None:
        return MAX_CENTRAL_WAREHOUSES
    return MAX_WAREHOUSES_PER_STORE


def missing_address_fields(*, province, city, address):
    """Every warehouse needs province, city and address.

    Sellers and the platform use them later for shipping and other work.
    Returns the names of the empty ones, in a fixed order.
    """
    values = {"province": province, "city": city, "address": address}
    return [name for name, value in values.items() if not str(value or "").strip()]