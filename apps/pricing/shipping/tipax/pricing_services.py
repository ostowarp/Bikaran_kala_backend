"""Tipax prices: build the request and read the answer. No database.

The client does the network. These functions build the package list and
read one rate for each package from the answer. The amount of a package
is its finalPrice rounded to a whole number. The unit of the amount is
not confirmed yet.
"""

import math
from decimal import ROUND_HALF_UP, Decimal

from .errors import TipaxBadResponseError

RATE_KEYS = (
    "regularRate",
    "regularPlusRate",
    "expressRate",
    "sameDayExpressRate",
    "airExpressRate",
)


def _is_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(value) and value >= 0


def _require_int(name, value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(name + " must be an integer")


def build_package(
    *,
    origin_city_id,
    destination_city_id,
    service_id,
    payment_type,
    pickup_type,
    distribution_type,
    weight=None,
    package_value=None,
    length=None,
    width=None,
    height=None,
):
    """Return one package input for the Pricing call."""
    required = {
        "origin_city_id": origin_city_id,
        "destination_city_id": destination_city_id,
        "service_id": service_id,
        "payment_type": payment_type,
        "pickup_type": pickup_type,
        "distribution_type": distribution_type,
    }
    for name, value in required.items():
        _require_int(name, value)
    package = {
        "origin": {"cityId": origin_city_id},
        "destination": {"cityId": destination_city_id},
        "serviceId": service_id,
        "paymentType": payment_type,
        "pickupType": pickup_type,
        "distributionType": distribution_type,
    }
    optional = {
        "weight": weight,
        "packageValue": package_value,
        "length": length,
        "width": width,
        "height": height,
    }
    for key, value in optional.items():
        if value is None:
            continue
        if not _is_number(value):
            raise ValueError(key + " must be a number of zero or more")
        package[key] = value
    return package


def pick_rate(row, service_id):
    """Return the rate of one service from a price row."""
    for key in RATE_KEYS:
        rate = row.get(key)
        if isinstance(rate, dict) and rate.get("serviceId") == service_id:
            return rate
    raise TipaxBadResponseError()


def rate_amount(rate):
    """Return the final price of a rate as a whole number."""
    value = rate.get("finalPrice")
    if not _is_number(value):
        raise TipaxBadResponseError()
    rounded = Decimal(str(value)).to_integral_value(rounding=ROUND_HALF_UP)
    return int(rounded)


def quote_packages(client, packages):
    """Return the total price (an int) of the packages."""
    if not packages:
        raise ValueError("packages must not be empty")
    rows = client.get_prices(packages)
    if len(rows) != len(packages):
        raise TipaxBadResponseError()
    total = 0
    for package, row in zip(packages, rows):
        total += rate_amount(pick_rate(row, package["serviceId"]))
    return total