from apps.pricing.currencies.conversion import convert_to_irr
from apps.pricing.exceptions import (
    CurrencyInactiveError,
    ExchangeRateNotFoundError,
    PricingValidationError,
)
from apps.pricing.models import StorePricingSettings


def rounding_units(store_ids):
    """{شناسهٔ فروشگاه: واحد گرد کردن}. فروشگاه بدون تنظیمات مقدار پیش‌فرض می‌گیرد."""
    store_ids = set(store_ids)
    default = StorePricingSettings().rounding_unit
    saved = dict(
        StorePricingSettings.objects.filter(store_id__in=store_ids).values_list(
            "store_id", "rounding_unit"
        )
    )
    return {store_id: saved.get(store_id, default) for store_id in store_ids}


def sale_price_rial(offer, units):
    """قیمت فروش پیشنهاد به ریال (Decimal)، یا None اگر قابل تبدیل نیست.
    `offer` باید از list_product_offers آمده باشد (دارای sale_prices).
    `units` خروجی rounding_units است.
    """
    prices = offer.sale_prices
    if not prices:
        return None
    price = prices[0]
    try:
        return convert_to_irr(
            price.amount, price.currency, rounding_unit=units[offer.store_id]
        )
    except (
        CurrencyInactiveError,
        ExchangeRateNotFoundError,
        PricingValidationError,
    ):
        return None


def format_rial(value):
    """مبلغ را بدون صفرهای آخر و بدون نماد علمی به متن تبدیل می‌کند."""
    return format(value.normalize(), "f")