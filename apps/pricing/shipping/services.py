"""Create and update shipping rates (platform admin only)."""

from django.db import IntegrityError, transaction

from apps.catalog.common.text import normalize_persian_text
from apps.core.audit import log_event
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import ShippingRate

PLACE_MAX_LENGTH = 100
AMOUNT_LIMIT = 10**12
LOCATION_FIELDS = (
    "origin_province",
    "origin_city",
    "destination_province",
    "destination_city",
)
DUPLICATE_MESSAGE = "برای این مبدأ و مقصد قبلاً نرخ فعالی ثبت شده است."


def _clean_place(value, label):
    if not isinstance(value, str):
        raise PricingValidationError(f"{label} باید متن باشد.")
    value = normalize_persian_text(value)
    if len(value) > PLACE_MAX_LENGTH:
        raise PricingValidationError(
            f"{label} نباید بیشتر از {PLACE_MAX_LENGTH} نویسه باشد."
        )
    return value


def _clean_amount(value):
    if isinstance(value, bool) or not isinstance(value, int):
        raise PricingValidationError(
            "هزینهٔ ارسال باید عدد صحیح (به ریال) باشد."
        )
    if not 0 <= value <= AMOUNT_LIMIT:
        raise PricingValidationError(
            f"هزینهٔ ارسال باید بین ۰ و {AMOUNT_LIMIT} ریال باشد."
        )
    return value


def _clean_bool(value, label):
    if not isinstance(value, bool):
        raise PricingValidationError(f"{label} باید true یا false باشد.")
    return value


def _clean_route(
    origin_province, origin_city, destination_province, destination_city
):
    route = {
        "origin_province": _clean_place(origin_province, "استان مبدأ"),
        "origin_city": _clean_place(origin_city, "شهر مبدأ"),
        "destination_province": _clean_place(
            destination_province, "استان مقصد"
        ),
        "destination_city": _clean_place(destination_city, "شهر مقصد"),
    }
    if route["origin_city"] and not route["origin_province"]:
        raise PricingValidationError(
            "برای شهر مبدأ باید استان مبدأ هم مشخص شود."
        )
    if route["destination_city"] and not route["destination_province"]:
        raise PricingValidationError(
            "برای شهر مقصد باید استان مقصد هم مشخص شود."
        )
    return route


def _active_duplicate_exists(route, *, exclude_pk=None):
    queryset = ShippingRate.objects.filter(is_active=True, **route)
    if exclude_pk is not None:
        queryset = queryset.exclude(pk=exclude_pk)
    return queryset.exists()


UPDATE_CLEANERS = {
    "amount_rial": _clean_amount,
    "is_active": lambda v: _clean_bool(v, "وضعیت فعال بودن"),
}


@transaction.atomic
def create_shipping_rate(
    *,
    actor,
    amount_rial,
    origin_province="",
    origin_city="",
    destination_province="",
    destination_city="",
    is_active=True,
):
    route = _clean_route(
        origin_province, origin_city, destination_province, destination_city
    )
    amount = _clean_amount(amount_rial)
    is_active = _clean_bool(is_active, "وضعیت فعال بودن")
    if is_active and _active_duplicate_exists(route):
        raise PricingValidationError(DUPLICATE_MESSAGE)
    try:
        with transaction.atomic():
            rate = ShippingRate.objects.create(
                created_by=actor,
                amount_rial=amount,
                is_active=is_active,
                **route,
            )
    except IntegrityError:
        raise PricingValidationError(DUPLICATE_MESSAGE)
    log_event(
        action="pricing.shipping_rate_created",
        actor=actor,
        target=rate,
        metadata={**route, "amount_rial": amount, "is_active": is_active},
    )
    return rate


@transaction.atomic
def update_shipping_rate(*, actor, rate, **changes):
    unknown = set(changes) - set(UPDATE_CLEANERS)
    if unknown:
        raise PricingValidationError(
            "این فیلدها قابل تغییر نیستند: " + "، ".join(sorted(unknown))
        )
    rate = ShippingRate.objects.select_for_update().get(pk=rate.pk)
    cleaned = {
        field: UPDATE_CLEANERS[field](value)
        for field, value in changes.items()
    }
    diff = {
        field: {"from": getattr(rate, field), "to": value}
        for field, value in cleaned.items()
        if getattr(rate, field) != value
    }
    if not diff:
        return rate

    if cleaned.get("is_active") is True and not rate.is_active:
        route = {field: getattr(rate, field) for field in LOCATION_FIELDS}
        if _active_duplicate_exists(route, exclude_pk=rate.pk):
            raise PricingValidationError(DUPLICATE_MESSAGE)

    for field in diff:
        setattr(rate, field, cleaned[field])
    try:
        with transaction.atomic():
            rate.save(update_fields=[*diff, "updated_at"])
    except IntegrityError:
        raise PricingValidationError(DUPLICATE_MESSAGE)
    log_event(
        action="pricing.shipping_rate_updated",
        actor=actor,
        target=rate,
        metadata={"changes": diff},
    )
    return rate