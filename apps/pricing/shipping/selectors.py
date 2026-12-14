"""Read-only queries for shipping rates."""

from apps.catalog.common.text import normalize_persian_text
from apps.pricing.exceptions import ShippingRateNotFoundError
from apps.pricing.models import ShippingRate


def list_shipping_rates(*, is_active=None):
    """Newest first. Optional filter on is_active."""
    queryset = ShippingRate.objects.all()
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    return queryset.order_by("-id")


def get_shipping_rate(rate_id):
    try:
        return ShippingRate.objects.get(pk=rate_id)
    except ShippingRate.DoesNotExist:
        raise ShippingRateNotFoundError()


def _level(province, city):
    """2 = city, 1 = province only, 0 = any."""
    if city:
        return 2
    if province:
        return 1
    return 0


def _specificity(rate):
    """Destination first, then origin, then the newest id."""
    return (
        _level(rate.destination_province, rate.destination_city),
        _level(rate.origin_province, rate.origin_city),
        rate.pk,
    )


def find_best_rate(
    *,
    origin_province,
    origin_city,
    destination_province,
    destination_city,
):
    """The most specific active rate for this route, or None.

    A rate matches when each of its filled fields equals the value
    given here. An empty field in the rate means "any".
    """
    origin_province = normalize_persian_text(origin_province)
    origin_city = normalize_persian_text(origin_city)
    destination_province = normalize_persian_text(destination_province)
    destination_city = normalize_persian_text(destination_city)

    candidates = ShippingRate.objects.filter(
        is_active=True,
        origin_province__in=["", origin_province],
        origin_city__in=["", origin_city],
        destination_province__in=["", destination_province],
        destination_city__in=["", destination_city],
    )
    return max(candidates, key=_specificity, default=None)