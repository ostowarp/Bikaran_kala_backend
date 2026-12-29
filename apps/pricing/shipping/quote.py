"""Shipping price for one package.

Free above the platform threshold, else the platform default.
"""

from collections import namedtuple

from apps.pricing.exceptions import (
    PricingValidationError,
    ShippingRouteNotPricedError,
)

from .settings_selectors import get_shipping_settings

SOURCE_FREE = "free"
SOURCE_DEFAULT = "default"
NOT_SET_MESSAGE = "مبلغ پیش‌فرض ارسال تنظیم نشده است."
VALUE_MESSAGE = "ارزش ارسال باید عدد صحیح و حداقل ۰ ریال باشد."

ShippingQuote = namedtuple("ShippingQuote", ["amount_rial", "source"])


def get_shipping_quote(
    *,
    origin_warehouse,
    destination_province,
    destination_city,
    shipment_value_rial,
    store_threshold_rial=None,
):
    """Shipping cost in rial for one package leaving one warehouse.

    A seller threshold, if given, replaces the platform threshold.
    A value equal to or above the free threshold ships for free. Any
    other value gets the default amount of the platform. If the
    default is not set, an error is raised: shipping is never
    silently free. The origin and destination are kept in the
    signature for the carrier API that comes later.
    """
    if (
        isinstance(shipment_value_rial, bool)
        or not isinstance(shipment_value_rial, int)
        or shipment_value_rial < 0
    ):
        raise PricingValidationError(VALUE_MESSAGE)
    values = get_shipping_settings()
    threshold = values["free_threshold_rial"]
    if store_threshold_rial is not None:
        threshold = store_threshold_rial
    if threshold is not None and shipment_value_rial >= threshold:
        return ShippingQuote(0, SOURCE_FREE)
    default = values["default_amount_rial"]
    if default is None:
        raise ShippingRouteNotPricedError(NOT_SET_MESSAGE)
    return ShippingQuote(default, SOURCE_DEFAULT)
