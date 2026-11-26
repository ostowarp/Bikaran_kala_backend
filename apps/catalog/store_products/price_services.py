from decimal import Decimal, InvalidOperation

from django.db import transaction

from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import PriceHistory, PriceKind, StorePrice, StoreProduct
from apps.core.audit import log_event

# ستون مبلغ max_digits=18 و decimal_places=4 دارد؛ پس ۱۴ رقم صحیح جا دارد.
AMOUNT_PLACES = 4
MAX_INTEGER_DIGITS = 14
_QUANT = Decimal(1).scaleb(-AMOUNT_PLACES)


def _check_kind(kind):
    if kind not in PriceKind.values:
        raise CatalogValidationError("نوع قیمت معتبر نیست.")


def _clean_amount(amount, currency):
    """مبلغ را به Decimal تبدیل و با قاعدهٔ ارز بررسی می‌کند."""
    try:
        value = Decimal(str(amount)).normalize()
    except InvalidOperation:
        raise CatalogValidationError("مبلغ باید یک عدد معتبر باشد.") from None
    if not value.is_finite():
        raise CatalogValidationError("مبلغ باید یک عدد معتبر باشد.")
    if value <= 0:
        raise CatalogValidationError("مبلغ باید بیشتر از صفر باشد.")
    allowed_places = min(currency.decimal_places, AMOUNT_PLACES)
    places = max(0, -value.as_tuple().exponent)
    if places > allowed_places:
        raise CatalogValidationError(
            f"ارز {currency.code} حداکثر {allowed_places} رقم اعشار می‌پذیرد."
        )
    if value.adjusted() + 1 > MAX_INTEGER_DIGITS:
        raise CatalogValidationError("مبلغ بیش از حد بزرگ است.")
    return value.quantize(_QUANT)


@transaction.atomic
def set_price(*, actor, store, store_product, kind, amount, currency):
    """قیمت فعلی را ثبت یا عوض می‌کند و در صورت تغییر، تاریخچه می‌نویسد.

    اگر مبلغ و ارز همان قبلی باشد، چیزی نوشته نمی‌شود.
    خروجی: ردیف StorePrice.
    """
    if store_product.store_id != store.pk:
        raise CatalogItemNotFoundError("کالای فروشگاه پیدا نشد.")
    _check_kind(kind)
    if not currency.is_active:
        raise CatalogValidationError(f"ارز {currency.code} غیرفعال است.")
    value = _clean_amount(amount, currency)

    # قفل ردیف کالا: دو تغییر هم‌زمان پشت‌سرهم انجام می‌شوند.
    StoreProduct.objects.select_for_update().get(pk=store_product.pk)
    current = (
        StorePrice.objects.select_related("currency")
        .filter(store_product=store_product, kind=kind)
        .first()
    )

    if current is None:
        old_amount, old_currency = None, None
        price = StorePrice.objects.create(
            store_product=store_product,
            kind=kind,
            amount=value,
            currency=currency,
            updated_by=actor,
        )
    else:
        if current.amount == value and current.currency_id == currency.pk:
            return current
        old_amount, old_currency = current.amount, current.currency
        current.amount = value
        current.currency = currency
        current.updated_by = actor
        current.save(
            update_fields=["amount", "currency", "updated_by", "updated_at"]
        )
        price = current

    PriceHistory.objects.create(
        store_product=store_product,
        kind=kind,
        old_amount=old_amount,
        old_currency=old_currency,
        new_amount=value,
        new_currency=currency,
        changed_by=actor,
    )
    log_event(
        action="catalog.store_price_changed",
        actor=actor,
        store=store,
        target=price,
        metadata={
            "store_product_id": store_product.pk,
            "kind": kind,
            "old_amount": str(old_amount) if old_amount is not None else None,
            "old_currency": old_currency.code if old_currency else None,
            "new_amount": str(value),
            "new_currency": currency.code,
        },
    )
    return price