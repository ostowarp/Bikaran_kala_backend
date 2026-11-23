from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.core.audit import log_event
from apps.pricing.exceptions import (
    PricingValidationError,
    TaxClassAlreadyExistsError,
    TaxRateConflictError,
)
from apps.pricing.models import StorePricingSettings, TaxClass, TaxRate
from apps.pricing.taxes.selectors import IN_STORE, ONLINE, get_current_tax_rate

PERCENT_DECIMAL_PLACES = Decimal("0.01")


def _clean_text(value, label, limit, *, required):
    if not isinstance(value, str):
        raise PricingValidationError(f"{label} باید متن باشد.")
    value = value.strip()
    if required and not value:
        raise PricingValidationError(f"{label} نباید خالی باشد.")
    if len(value) > limit:
        raise PricingValidationError(f"{label} نباید بیشتر از {limit} نویسه باشد.")
    return value


def _clean_bool(value, label):
    if not isinstance(value, bool):
        raise PricingValidationError(f"{label} باید true یا false باشد.")
    return value


def _clean_percent(value, label):
    try:
        percent = value if isinstance(value, Decimal) else Decimal(str(value))
    except InvalidOperation:
        raise PricingValidationError(f"{label} عدد معتبری نیست.")
    if not percent.is_finite() or percent < 0 or percent > 100:
        raise PricingValidationError(f"{label} باید عددی بین ۰ تا ۱۰۰ باشد.")
    if percent != percent.quantize(PERCENT_DECIMAL_PLACES):
        raise PricingValidationError(f"{label} حداکثر ۲ رقم اعشار می‌تواند داشته باشد.")
    return percent


TAX_CLASS_CLEANERS = {
    "name": lambda v: _clean_text(v, "نام طبقه", 100, required=True),
    "description": lambda v: _clean_text(v, "توضیح", 255, required=False),
    "is_active": lambda v: _clean_bool(v, "وضعیت فعال بودن"),
}


@transaction.atomic
def create_tax_class(*, actor, store, name, description="", is_active=True):
    values = {
        "name": TAX_CLASS_CLEANERS["name"](name),
        "description": TAX_CLASS_CLEANERS["description"](description),
        "is_active": TAX_CLASS_CLEANERS["is_active"](is_active),
    }
    if TaxClass.objects.filter(store=store, name=values["name"]).exists():
        raise TaxClassAlreadyExistsError()
    tax_class = TaxClass.objects.create(store=store, **values)
    log_event(
        action="pricing.tax_class_created",
        actor=actor,
        store=store,
        target=tax_class,
        metadata={"name": tax_class.name},
    )
    return tax_class


@transaction.atomic
def update_tax_class(*, actor, tax_class, **changes):
    unknown = set(changes) - set(TAX_CLASS_CLEANERS)
    if unknown:
        raise PricingValidationError(
            "این فیلدها قابل تغییر نیستند: " + "، ".join(sorted(unknown))
        )
    tax_class = TaxClass.objects.select_for_update().get(pk=tax_class.pk)
    cleaned = {
        field: TAX_CLASS_CLEANERS[field](value) for field, value in changes.items()
    }

    if (
        "name" in cleaned
        and TaxClass.objects.filter(store_id=tax_class.store_id, name=cleaned["name"])
        .exclude(pk=tax_class.pk)
        .exists()
    ):
        raise TaxClassAlreadyExistsError()
    if (
        cleaned.get("is_active") is False
        and tax_class.is_active
        and StorePricingSettings.objects.filter(
            store_id=tax_class.store_id, default_tax_class=tax_class
        ).exists()
    ):
        raise PricingValidationError(
            "این طبقه، طبقهٔ مالیاتی پیش‌فرض فروشگاه است؛ اول پیش‌فرض را تغییر بده."
        )

    diff = {
        field: {"from": getattr(tax_class, field), "to": value}
        for field, value in cleaned.items()
        if getattr(tax_class, field) != value
    }
    if not diff:
        return tax_class

    for field in diff:
        setattr(tax_class, field, cleaned[field])
    tax_class.save(update_fields=[*diff, "updated_at"])
    log_event(
        action="pricing.tax_class_updated",
        actor=actor,
        store=tax_class.store,
        target=tax_class,
        metadata={"name": tax_class.name, "changes": diff},
    )
    return tax_class


@transaction.atomic
def record_tax_rate(
    *,
    actor,
    tax_class,
    rate_percent_in_store,
    rate_percent_online=None,
    effective_from=None,
):
    tax_class = TaxClass.objects.select_for_update().get(pk=tax_class.pk)
    if not tax_class.is_active:
        raise PricingValidationError(
            "این طبقه غیرفعال است؛ برای ثبت نرخ جدید اول فعالش کن."
        )

    in_store = _clean_percent(rate_percent_in_store, "درصد مالیات حضوری")
    online_defaulted = rate_percent_online is None
    if online_defaulted:
        online = in_store
    else:
        online = _clean_percent(rate_percent_online, "درصد مالیات آنلاین")

    if effective_from is None:
        effective_from = timezone.now()
    if timezone.is_naive(effective_from):
        raise PricingValidationError("زمان شروع باید همراه منطقهٔ زمانی باشد.")
    if TaxRate.objects.filter(
        tax_class=tax_class, effective_from=effective_from
    ).exists():
        raise TaxRateConflictError()

    previous_in_store = get_current_tax_rate(tax_class, IN_STORE, at=effective_from)
    previous_online = get_current_tax_rate(tax_class, ONLINE, at=effective_from)

    tax_rate = TaxRate.objects.create(
        tax_class=tax_class,
        rate_percent_in_store=in_store,
        rate_percent_online=online,
        effective_from=effective_from,
        created_by=actor,
    )
    log_event(
        action="pricing.tax_rate_recorded",
        actor=actor,
        store=tax_class.store,
        target=tax_rate,
        metadata={
            "tax_class": tax_class.name,
            "in_store": str(in_store),
            "online": str(online),
            "online_defaulted": online_defaulted,
            "previous_in_store": (
                None if previous_in_store is None else str(previous_in_store)
            ),
            "previous_online": (
                None if previous_online is None else str(previous_online)
            ),
            "effective_from": effective_from.isoformat(),
        },
    )
    return tax_rate