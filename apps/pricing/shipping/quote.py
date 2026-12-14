"""Shipping price for one package. Manual rates only for now."""

from apps.pricing.exceptions import ShippingRouteNotPricedError

from . import selectors


def get_shipping_quote(
    *, origin_warehouse, destination_province, destination_city
):
    """Shipping cost in rial for one package leaving one warehouse.

    The origin is the province and city of the warehouse the goods
    leave from. If no rate matches, an error is raised. Shipping is
    never silently free.
    """
    rate = selectors.find_best_rate(
        origin_province=origin_warehouse.province,
        origin_city=origin_warehouse.city,
        destination_province=destination_province,
        destination_city=destination_city,
    )
    if rate is None:
        raise ShippingRouteNotPricedError()
    return rate.amount_rial