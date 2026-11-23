from decimal import Decimal, InvalidOperation

from apps.pricing.currencies.selectors import get_current_rate
from apps.pricing.exceptions import (
    CurrencyInactiveError,
    ExchangeRateNotFoundError,
    PricingValidationError,
)

DEFAULT_ROUNDING_UNIT = 1000


def _to_decimal(amount):
    if isinstance(amount, Decimal):
        value = amount
    else:
        try:
            value = Decimal(str(amount))
        except InvalidOperation:
            raise PricingValidationError("مبلغ واردشده عدد معتبری نیست.")
    if not value.is_finite():
        raise PricingValidationError("مبلغ واردشده عدد معتبری نیست.")
    return value


def convert_to_irr(amount, currency, at=None, rounding_unit=DEFAULT_ROUNDING_UNIT):
    """مبلغ ارزی را به ریال تبدیل می‌کند.

    ارز پایه (ریال) بدون گرد کردن برمی‌گردد؛ ارزهای دیگر رو به پایین
    به مضرب rounding_unit گرد می‌شوند.
    """
    amount = _to_decimal(amount)
    if amount <= 0:
        raise PricingValidationError("مبلغ باید بیشتر از صفر باشد.")
    if rounding_unit < 1:
        raise PricingValidationError("واحد گرد کردن باید حداقل ۱ باشد.")
    if not currency.is_active:
        raise CurrencyInactiveError(f"ارز {currency.code} غیرفعال است.")
    if currency.is_base:
        return amount

    rate = get_current_rate(currency, at=at)
    if rate is None:
        raise ExchangeRateNotFoundError(f"برای ارز {currency.code} نرخی ثبت نشده است.")

    unit = Decimal(int(rounding_unit))
    result = ((amount * rate) // unit) * unit
    if result <= 0:
        raise PricingValidationError(
            "مبلغ پس از تبدیل به ریال کمتر از واحد گرد کردن است."
        )
    return result