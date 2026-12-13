"""Write operations of the sale invoices.

For now this file only prices the lines. The sale itself comes later.
"""
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.invoices import rules
from apps.pricing.currencies.conversion import convert_to_irr

from . import selectors

_NOT_DEFINED = "این کالا در فروشگاه فروشنده تعریف نشده است."
_INACTIVE = "این کالا در فروشگاه غیرفعال است."
_NO_PRICE = "قیمت فروش ثبت نشده است."
_NOT_WHOLE = (
    "قیمت فروش در ارز پایه باید عدد صحیح ریال باشد."
)


def _variant_id(raw):
    """Id of the variant of a raw line; None when the line has none."""
    if not isinstance(raw, dict):
        return None
    return getattr(raw.get("variant"), "pk", None)


def _to_rial(price, at, unit):
    """Price in whole rials; a foreign price is rounded down."""
    try:
        value = convert_to_irr(
            price.amount, price.currency, at=at, rounding_unit=unit
        )
    except APIException as exc:
        raise rules.InvoiceRuleError(str(exc.detail)) from exc
    if value != value.to_integral_value():
        raise rules.InvoiceRuleError(_NOT_WHOLE)
    return int(value)


def _row_price(offer, at, unit, cache):
    """Whole-rial sale price of one offer; raise InvoiceRuleError."""
    if offer is None:
        raise rules.InvoiceRuleError(_NOT_DEFINED)
    store_product, price = offer
    if not store_product.is_active:
        raise rules.InvoiceRuleError(_INACTIVE)
    if price is None:
        raise rules.InvoiceRuleError(_NO_PRICE)
    key = (price.currency_id, price.amount)
    if key not in cache:
        try:
            cache[key] = _to_rial(price, at, unit)
        except rules.InvoiceRuleError as exc:
            cache[key] = exc
    result = cache[key]
    if isinstance(result, rules.InvoiceRuleError):
        raise result
    return result


def price_lines(store, lines, *, at=None):
    """Give every line the sale price of the store, in whole rials.

    A line is a dict with variant, quantity and discount_amount. The
    result has the same lines in the same order, each with unit_price.
    The price is always read from the server; a unit_price that came
    with the line is replaced.

    Every bad line is reported together as {"lines": ["row N: ..."]}.
    A line that has no variant (or is not a dict) is returned as it is,
    because issue_invoice judges the shape of the lines. So a price
    error is reported before a quantity error.
    """
    if not isinstance(lines, (list, tuple)):
        return lines
    ids = {_variant_id(raw) for raw in lines} - {None}
    if not ids:
        return list(lines)
    at = at or timezone.now()
    offers = selectors.sale_offers(store, ids)
    unit = selectors.store_rounding_unit(store)
    cache, priced, errors = {}, [], []
    for number, raw in enumerate(lines, start=1):
        variant_id = _variant_id(raw)
        if variant_id is None:
            priced.append(raw)
            continue
        try:
            price = _row_price(offers.get(variant_id), at, unit, cache)
        except rules.InvoiceRuleError as exc:
            errors.append(f"ردیف {number}: {exc}")
            continue
        priced.append({**raw, "unit_price": price})
    if errors:
        raise ValidationError({"lines": errors})
    return priced