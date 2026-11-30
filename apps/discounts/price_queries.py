from django.db.models import (
    DateTimeField,
    DecimalField,
    ExpressionWrapper,
    F,
    IntegerField,
    Q,
    Subquery,
    Value,
)
from django.db.models.functions import Floor

from apps.discounts.models import Discount
from apps.discounts.store_discounts.selectors import current_filter

MARKETPLACE_CHANNELS = (Discount.Channel.MARKETPLACE, Discount.Channel.ALL)
_MONEY = DecimalField(max_digits=30, decimal_places=4)


def _best_discounts(store_id, store_product_id, now=None):
    """تخفیف‌های الان‌فعالِ بازارگاه برای یک پیشنهاد؛ بهترین اول.

    store_id و store_product_id معمولاً OuterRef هستند.
    تخفیف باید روی خود کالای فروشگاه یا روی یکی از دسته‌های مستقیمش باشد.
    """
    return (
        Discount.objects.filter(
            current_filter(now),
            store_id=store_id,
            channel__in=MARKETPLACE_CHANNELS,
        )
        .filter(
            Q(store_product_id=store_product_id)
            | Q(store_category__product_links__store_product_id=store_product_id)
        )
        .order_by("-percent", F("ends_at").desc(nulls_first=True), "id")
    )


def best_percent(store_id, store_product_id, now=None):
    """درصد بهترین تخفیف (یا None) به‌صورت Subquery."""
    queryset = _best_discounts(store_id, store_product_id, now)
    return Subquery(queryset.values("percent")[:1], output_field=IntegerField())


def best_ends_at(store_id, store_product_id, now=None):
    """زمان پایان بهترین تخفیف (یا None) به‌صورت Subquery."""
    queryset = _best_discounts(store_id, store_product_id, now)
    return Subquery(queryset.values("ends_at")[:1], output_field=DateTimeField())


def discount_amount(price, percent):
    """مبلغ تخفیف در SQL: floor(قیمت × درصد ÷ ۱۰۰)."""
    return Floor(
        ExpressionWrapper(price * percent / Value(100), output_field=_MONEY)
    )


def apply_percent(amount, percent):
    """همان محاسبه در پایتون: قیمت بعد از تخفیف. درصد خالی یعنی بدون تخفیف."""
    if not percent:
        return amount
    return amount - (amount * percent) // 100