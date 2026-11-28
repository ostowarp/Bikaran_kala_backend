from django.db.models import (
    Case,
    DecimalField,
    ExpressionWrapper,
    F,
    IntegerField,
    OuterRef,
    Subquery,
    When,
)
from django.db.models.functions import Cast, Coalesce, Mod
from django.utils import timezone

from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import PriceKind, StorePrice
from apps.pricing.models import ExchangeRate, StorePricingSettings

from .selectors import visible_offers

RIAL_FIELD = DecimalField(max_digits=30, decimal_places=4)

SORT_DEFAULT = "newest"
SORT_ORDERINGS = {
    "newest": ("-created_at", "id"),
    "cheapest": ("min_price", "id"),
    "expensive": ("-min_price", "id"),
}


def parse_sort(value):
    """مقدار ?sort= را بررسی می‌کند. خالی: پیش‌فرض. ناشناخته یا popular: ۴۰۰."""
    value = (value or "").strip()
    if not value:
        return SORT_DEFAULT
    if value == "popular":
        raise CatalogValidationError(
            "مرتب‌سازی بر اساس محبوب‌ترین هنوز فعال نیست."
        )
    if value not in SORT_ORDERINGS:
        allowed = ", ".join(SORT_ORDERINGS)
        raise CatalogValidationError(f"مقدار sort باید یکی از این‌ها باشد: {allowed}.")
    return value


def _sale_rial():
    """قیمت فروش به ریال، با همان قاعدهٔ convert_to_irr (ارز پایه بدون گرد کردن)."""
    current_rate = (
        ExchangeRate.objects.filter(
            currency_id=OuterRef("currency_id"), effective_from__lte=timezone.now()
        )
        .order_by("-effective_from", "-id")
        .values("rate_to_irr")[:1]
    )
    unit = Cast(
        Coalesce(
            "store_product__store__pricing_settings__rounding_unit",
            StorePricingSettings().rounding_unit,
            output_field=IntegerField(),
        ),
        output_field=RIAL_FIELD,
    )
    raw = ExpressionWrapper(
        F("amount") * Subquery(current_rate), output_field=RIAL_FIELD
    )
    rounded = ExpressionWrapper(raw - Mod(raw, unit), output_field=RIAL_FIELD)
    return Case(
        When(currency__is_base=True, then=F("amount")),
        default=rounded,
        output_field=RIAL_FIELD,
    )


def _min_price():
    """کمترین قیمت ریالی در پیشنهادهای قابل نمایش هر کالا (برای هر ردیف کالا)."""
    prices = (
        StorePrice.objects.filter(
            kind=PriceKind.SALE,
            currency__is_active=True,
            store_product__in=visible_offers(),
            store_product__variant__product_id=OuterRef("pk"),
        )
        .annotate(rial=_sale_rial())
        .order_by("rial")
        .values("rial")[:1]
    )
    return Subquery(prices, output_field=RIAL_FIELD)


def apply_listing_order(queryset, sort=SORT_DEFAULT):
    """min_price را به هر کالا اضافه می‌کند و بر اساس sort مرتب می‌کند."""
    queryset = queryset.annotate(min_price=_min_price())
    return queryset.order_by(*SORT_ORDERINGS[sort])