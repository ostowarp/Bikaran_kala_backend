from django.db.models import (
    Case,
    DateTimeField,
    DecimalField,
    ExpressionWrapper,
    F,
    IntegerField,
    Q,
    Subquery,
    Value,
    When,
)
from django.db.models.functions import Floor, Greatest
from django.db.models.lookups import GreaterThan, IsNull

from apps.catalog.models import Category
from apps.discounts.models import Discount, PlatformDiscount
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


_VARIANT_LINK = "variants__store_products"
_PRODUCT_LINK = "products__" + _VARIANT_LINK


def _platform_discounts(store_product_id, now=None):
    """تخفیف‌های الان‌فعال پلتفرم برای یک پیشنهاد؛ بهترین اول.

    شامل: همهٔ کالاها، همین کالای کاتالوگ، و دستهٔ کالا یا هر
    والد آن (تا حداکثر عمق دسته‌بندی).
    """
    kinds = PlatformDiscount.Target
    match = Q(target_type=kinds.ALL) | Q(
        target_type=kinds.PRODUCT,
        **{"catalog_product__" + _VARIANT_LINK: store_product_id},
    )
    for depth in range(Category.MAX_DEPTH):
        path = "category__" + "children__" * depth + _PRODUCT_LINK
        match |= Q(target_type=kinds.CATEGORY, **{path: store_product_id})
    return (
        PlatformDiscount.objects.filter(current_filter(now))
        .filter(match)
        .order_by("-percent", F("ends_at").desc(nulls_first=True), "id")
    )


def _first(queryset, field, output_field):
    return Subquery(queryset.values(field)[:1], output_field=output_field)


def _seller_percent(store_id, store_product_id, now=None):
    queryset = _best_discounts(store_id, store_product_id, now)
    return _first(queryset, "percent", IntegerField())


def _seller_ends_at(store_id, store_product_id, now=None):
    queryset = _best_discounts(store_id, store_product_id, now)
    return _first(queryset, "ends_at", DateTimeField())


def _platform_percent(store_product_id, now=None):
    queryset = _platform_discounts(store_product_id, now)
    return _first(queryset, "percent", IntegerField())


def _platform_ends_at(store_product_id, now=None):
    queryset = _platform_discounts(store_product_id, now)
    return _first(queryset, "ends_at", DateTimeField())


def best_percent(store_id, store_product_id, now=None):
    """بیشترین درصد بین تخفیف فروشنده و پلتفرم (یا None)؛ جمع نمی‌شوند."""
    return Greatest(
        _seller_percent(store_id, store_product_id, now),
        _platform_percent(store_product_id, now),
        output_field=IntegerField(),
    )


def best_ends_at(store_id, store_product_id, now=None):
    """زمان پایان همان تخفیفی که درصدش برنده است (در تساوی: فروشنده)."""
    seller = _seller_percent(store_id, store_product_id, now)
    platform = _platform_percent(store_product_id, now)
    return Case(
        When(
            IsNull(seller, True),
            then=_platform_ends_at(store_product_id, now),
        ),
        When(
            IsNull(platform, True),
            then=_seller_ends_at(store_id, store_product_id, now),
        ),
        When(
            GreaterThan(platform, seller),
            then=_platform_ends_at(store_product_id, now),
        ),
        default=_seller_ends_at(store_id, store_product_id, now),
        output_field=DateTimeField(),
    )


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