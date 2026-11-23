from decimal import Decimal

from django.utils import timezone

from apps.pricing.exceptions import CurrencyNotFoundError
from apps.pricing.models import Currency, ExchangeRate


def get_current_rate(currency, at=None):
    """نرخ جاری ارز به ریال؛ برای ارز پایه ۱، و اگر نرخی نباشد None."""
    if currency.is_base:
        return Decimal("1")
    at = at or timezone.now()
    return (
        ExchangeRate.objects.filter(currency=currency, effective_from__lte=at)
        .order_by("-effective_from", "-id")
        .values_list("rate_to_irr", flat=True)
        .first()
    )


def list_currencies(*, is_active=None):
    """فهرست ارزها: ارز پایه اول، بعد به ترتیب کد. با is_active فیلتر می‌شود."""
    queryset = Currency.objects.all()
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    return queryset.order_by("-is_base", "code")


def get_currency(currency_id):
    try:
        return Currency.objects.get(pk=currency_id)
    except Currency.DoesNotExist:
        raise CurrencyNotFoundError()


def list_exchange_rates(currency):
    """تاریخچهٔ نرخ‌های یک ارز، جدیدترین اول."""
    return ExchangeRate.objects.filter(currency=currency).order_by(
        "-effective_from", "-id"
    )