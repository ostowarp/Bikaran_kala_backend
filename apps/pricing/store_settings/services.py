from django.db import transaction

from apps.core.audit import log_event
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import StorePricingSettings, TaxClass

MAX_REPRICE_INTERVAL_DAYS = 365
MAX_ROUNDING_UNIT = 1_000_000
MAX_FREE_SHIPPING_THRESHOLD = 10**13


def _clean_bool(value, label):
    if not isinstance(value, bool):
        raise PricingValidationError(f"{label} باید true یا false باشد.")
    return value


def _clean_int(value, label, minimum, maximum):
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not minimum <= value <= maximum
    ):
        raise PricingValidationError(
            f"{label} باید عدد صحیحی بین {minimum} تا {maximum} باشد."
        )
    return value


def _clean_optional_int(value, label, minimum, maximum):
    if value is None:
        return None
    return _clean_int(value, label, minimum, maximum)


def _clean_default_tax_class(value, store):
    if value is None:
        return None
    if not isinstance(value, TaxClass):
        raise PricingValidationError("طبقهٔ مالیاتی پیش‌فرض نامعتبر است.")
    if value.store_id != store.pk:
        raise PricingValidationError("این طبقهٔ مالیاتی مال این فروشگاه نیست.")
    value = TaxClass.objects.select_for_update().get(pk=value.pk)
    if not value.is_active:
        raise PricingValidationError(
            "طبقهٔ مالیاتی غیرفعال را نمی‌توان پیش‌فرض کرد."
        )
    return value


SIMPLE_CLEANERS = {
    "reprice_enabled": lambda v: _clean_bool(v, "بازقیمت‌گذاری خودکار"),
    "reprice_interval_days": lambda v: _clean_int(
        v, "فاصلهٔ بازقیمت‌گذاری", 1, MAX_REPRICE_INTERVAL_DAYS
    ),
    "rounding_unit": lambda v: _clean_int(v, "واحد گرد کردن", 1, MAX_ROUNDING_UNIT),
    "prices_include_tax": lambda v: _clean_bool(v, "شامل مالیات بودن قیمت‌ها"),
    "free_shipping_threshold_rial": lambda v: _clean_optional_int(
        v, "آستانهٔ ارسال رایگان", 1, MAX_FREE_SHIPPING_THRESHOLD
    ),
}
EDITABLE_FIELDS = {*SIMPLE_CLEANERS, "default_tax_class"}


@transaction.atomic
def update_pricing_settings(*, actor, store, **changes):
    unknown = set(changes) - EDITABLE_FIELDS
    if unknown:
        raise PricingValidationError(
            "این فیلدها قابل تغییر نیستند: " + "، ".join(sorted(unknown))
        )

    cleaned = {}
    for field, value in changes.items():
        if field == "default_tax_class":
            cleaned[field] = _clean_default_tax_class(value, store)
        else:
            cleaned[field] = SIMPLE_CLEANERS[field](value)

    StorePricingSettings.objects.get_or_create(store=store)
    row = StorePricingSettings.objects.select_for_update().get(store=store)

    diff = {}
    for field, value in cleaned.items():
        if field == "default_tax_class":
            old = row.default_tax_class_id
            new = None if value is None else value.pk
        else:
            old = getattr(row, field)
            new = value
        if old != new:
            diff[field] = {"from": old, "to": new}
            setattr(row, field, value)
    if not diff:
        return row

    row.save(update_fields=[*diff, "updated_at"])
    log_event(
        action="pricing.settings_updated",
        actor=actor,
        store=store,
        target=row,
        metadata={"changes": diff},
    )
    return row