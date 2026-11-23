from decimal import Decimal

from django.utils import timezone

from apps.pricing.models import ExchangeRate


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