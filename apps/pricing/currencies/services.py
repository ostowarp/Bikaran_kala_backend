import re
from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.core.audit import log_event
from apps.pricing.currencies.selectors import get_current_rate
from apps.pricing.exceptions import (
    CurrencyAlreadyExistsError,
    ExchangeRateConflictError,
    PricingValidationError,
    RateChangeTooLargeError,
)
from apps.pricing.models import Currency, ExchangeRate

# اگر نرخ جدید بیش از این درصد با نرخ قبلی فرق کند، بدون confirm رد می‌شود.
MAX_RATE_CHANGE_PERCENT = Decimal("30")

RATE_DECIMAL_PLACES = Decimal("0.0001")
RATE_LIMIT = Decimal(10) ** 14
CURRENCY_CODE_RE = re.compile(r"^[A-Z0-9]{2,10}$")


def _clean_text(value, label, limit, *, required):
    if not isinstance(value, str):
        raise PricingValidationError(f"{label} باید متن باشد.")
    value = value.strip()
    if required and not value:
        raise PricingValidationError(f"{label} نباید خالی باشد.")
    if len(value) > limit:
        raise PricingValidationError(f"{label} نباید بیشتر از {limit} نویسه باشد.")
    return value


def _clean_decimal_places(value):
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 8:
        raise PricingValidationError("تعداد اعشار باید عددی بین ۰ تا ۸ باشد.")
    return value


def _clean_bool(value, label):
    if not isinstance(value, bool):
        raise PricingValidationError(f"{label} باید true یا false باشد.")
    return value


CURRENCY_CLEANERS = {
    "name": lambda v: _clean_text(v, "نام ارز", 100, required=True),
    "symbol": lambda v: _clean_text(v, "نماد ارز", 10, required=False),
    "decimal_places": _clean_decimal_places,
    "is_active": lambda v: _clean_bool(v, "وضعیت فعال بودن"),
}


def _clean_rate(value):
    try:
        rate = value if isinstance(value, Decimal) else Decimal(str(value))
    except InvalidOperation:
        raise PricingValidationError("نرخ واردشده عدد معتبری نیست.")
    if not rate.is_finite() or rate <= 0:
        raise PricingValidationError("نرخ باید عددی بزرگ‌تر از صفر باشد.")
    if rate >= RATE_LIMIT:
        raise PricingValidationError("نرخ واردشده بیش از حد بزرگ است.")
    if rate != rate.quantize(RATE_DECIMAL_PLACES):
        raise PricingValidationError("نرخ حداکثر ۴ رقم اعشار می‌تواند داشته باشد.")
    return rate


@transaction.atomic
def create_currency(
    *, actor, code, name, symbol="", decimal_places=2, is_active=True
):
    code = _clean_text(code, "کد ارز", 10, required=True).upper()
    if not CURRENCY_CODE_RE.match(code):
        raise PricingValidationError(
            "کد ارز باید ۲ تا ۱۰ حرف انگلیسی یا عدد باشد (مثل USD)."
        )
    values = {
        "name": CURRENCY_CLEANERS["name"](name),
        "symbol": CURRENCY_CLEANERS["symbol"](symbol),
        "decimal_places": CURRENCY_CLEANERS["decimal_places"](decimal_places),
        "is_active": CURRENCY_CLEANERS["is_active"](is_active),
    }
    if Currency.objects.filter(code=code).exists():
        raise CurrencyAlreadyExistsError(f"ارزی با کد {code} قبلاً ثبت شده است.")
    currency = Currency.objects.create(code=code, is_base=False, **values)
    log_event(
        action="pricing.currency_created",
        actor=actor,
        target=currency,
        metadata={"code": currency.code, "name": currency.name},
    )
    return currency


@transaction.atomic
def update_currency(*, actor, currency, **changes):
    unknown = set(changes) - set(CURRENCY_CLEANERS)
    if unknown:
        raise PricingValidationError(
            "این فیلدها قابل تغییر نیستند: " + "، ".join(sorted(unknown))
        )
    currency = Currency.objects.select_for_update().get(pk=currency.pk)
    cleaned = {field: CURRENCY_CLEANERS[field](value) for field, value in changes.items()}
    if cleaned.get("is_active") is False and currency.is_base:
        raise PricingValidationError("ارز پایه (ریال) را نمی‌توان غیرفعال کرد.")

    diff = {
        field: {"from": getattr(currency, field), "to": value}
        for field, value in cleaned.items()
        if getattr(currency, field) != value
    }
    if not diff:
        return currency

    for field in diff:
        setattr(currency, field, cleaned[field])
    currency.save(update_fields=[*diff, "updated_at"])
    log_event(
        action="pricing.currency_updated",
        actor=actor,
        target=currency,
        metadata={"code": currency.code, "changes": diff},
    )
    return currency


@transaction.atomic
def record_exchange_rate(
    *, actor, currency, rate, effective_from=None, note="", confirm=False
):
    currency = Currency.objects.select_for_update().get(pk=currency.pk)
    if currency.is_base:
        raise PricingValidationError("نرخ ارز پایه همیشه ۱ است و ثبت نمی‌شود.")
    rate = _clean_rate(rate)
    note = _clean_text(note, "یادداشت", 255, required=False)

    if effective_from is None:
        effective_from = timezone.now()
    if timezone.is_naive(effective_from):
        raise PricingValidationError("زمان شروع باید همراه منطقهٔ زمانی باشد.")
    if ExchangeRate.objects.filter(
        currency=currency, effective_from=effective_from
    ).exists():
        raise ExchangeRateConflictError()

    previous = get_current_rate(currency, at=effective_from)
    change_percent = None
    overridden = False
    if previous is not None:
        change_percent = abs(rate - previous) / previous * 100
        if change_percent > MAX_RATE_CHANGE_PERCENT:
            if confirm is not True:
                raise RateChangeTooLargeError(
                    f"نرخ جدید {change_percent.quantize(Decimal('0.1'))}٪ با نرخ قبلی "
                    f"({previous:f}) فرق دارد و از حد مجاز {MAX_RATE_CHANGE_PERCENT}٪ "
                    "بیشتر است. اگر مطمئنی، با confirm=true دوباره ثبت کن."
                )
            overridden = True

    exchange_rate = ExchangeRate.objects.create(
        currency=currency,
        rate_to_irr=rate,
        effective_from=effective_from,
        created_by=actor,
        note=note,
    )
    log_event(
        action="pricing.exchange_rate_recorded",
        actor=actor,
        target=exchange_rate,
        metadata={
            "currency": currency.code,
            "rate_to_irr": str(rate),
            "previous_rate": None if previous is None else str(previous),
            "change_percent": (
                None if change_percent is None else str(change_percent.quantize(Decimal("0.01")))
            ),
            "effective_from": effective_from.isoformat(),
            "guard_overridden": overridden,
        },
    )
    return exchange_rate