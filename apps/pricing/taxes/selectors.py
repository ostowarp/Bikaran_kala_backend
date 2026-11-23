from django.utils import timezone

from apps.pricing.exceptions import PricingValidationError, TaxClassNotFoundError
from apps.pricing.models import TaxClass, TaxRate

IN_STORE = "in_store"
ONLINE = "online"

# نوع فروش ← نام فیلد درصد در مدل TaxRate
CHANNEL_FIELDS = {
    IN_STORE: "rate_percent_in_store",
    ONLINE: "rate_percent_online",
}


def get_current_tax_rate(tax_class, channel, at=None):
    """نرخ جاری مالیات (درصد) یک طبقه برای نوع فروش؛ اگر نرخی نباشد None."""
    field = CHANNEL_FIELDS.get(channel) if isinstance(channel, str) else None
    if field is None:
        raise PricingValidationError(
            "نوع فروش باید in_store (حضوری) یا online (آنلاین) باشد."
        )
    at = at or timezone.now()
    return (
        TaxRate.objects.filter(tax_class=tax_class, effective_from__lte=at)
        .order_by("-effective_from", "-id")
        .values_list(field, flat=True)
        .first()
    )


def list_tax_classes(store, *, include_inactive=True):
    queryset = TaxClass.objects.filter(store=store)
    if not include_inactive:
        queryset = queryset.filter(is_active=True)
    return queryset


def list_tax_rates(tax_class):
    return TaxRate.objects.filter(tax_class=tax_class)


def get_store_tax_class(store, tax_class_id):
    """طبقه را فقط در محدودهٔ همین فروشگاه پیدا می‌کند (anti-IDOR)."""
    try:
        return TaxClass.objects.get(store=store, pk=tax_class_id)
    except (TaxClass.DoesNotExist, ValueError, TypeError):
        raise TaxClassNotFoundError()