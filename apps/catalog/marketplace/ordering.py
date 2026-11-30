from django.db.models import (
    Case,
    DateTimeField,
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
from apps.discounts.price_queries import best_ends_at, best_percent, discount_amount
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


def _priced_sale_prices():
    """قیمت‌های فروش پیشنهادهای قابل نمایش یک کالا، همراه با ریال، درصد و قیمت نهایی.

    باید داخل Subquery بیاید و با OuterRef("pk") به ردیف کالا وصل می‌شود.
    """
    store_id = OuterRef("store_product__store_id")
    offer_id = OuterRef("store_product_id")
    return (
        StorePrice.objects.filter(
            kind=PriceKind.SALE,
            currency__is_active=True,
            store_product__in=visible_offers(),
            store_product__variant__product_id=OuterRef("pk"),
        )
        .annotate(
            rial=_sale_rial(),
            percent=Coalesce(
                best_percent(store_id, offer_id), 0, output_field=IntegerField()
            ),
            discount_ends=best_ends_at(store_id, offer_id),
        )
        .annotate(
            final=ExpressionWrapper(
                F("rial") - discount_amount(F("rial"), F("percent")),
                output_field=RIAL_FIELD,
            )
        )
    )


def _cheapest_offer_value(column, output_field):
    """مقدار یک ستون از پیشنهادی که کمترین قیمت نهایی (بعد از تخفیف) را دارد."""
    cheapest = _priced_sale_prices().order_by("final", "id").values(column)[:1]
    return Subquery(cheapest, output_field=output_field)


def _min_price():
    """کمترین قیمت نهایی (بعد از تخفیف) در پیشنهادهای قابل نمایش هر کالا."""
    return _cheapest_offer_value("final", RIAL_FIELD)


def apply_listing_order(queryset, sort=SORT_DEFAULT):
    """قیمت نهایی و اطلاعات تخفیف را به هر کالا اضافه می‌کند و مرتب می‌کند."""
    queryset = queryset.annotate(
        min_price=_min_price(),
        price_before_discount=_cheapest_offer_value("rial", RIAL_FIELD),
        discount_percent=_cheapest_offer_value("percent", IntegerField()),
        discount_ends_at=_cheapest_offer_value("discount_ends", DateTimeField()),
    )
    return queryset.order_by(*SORT_ORDERINGS[sort])