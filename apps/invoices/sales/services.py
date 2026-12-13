"""Write operations of the sale invoices.

The sale takes the price of every line from the server, issues the
invoice and takes the goods out of the warehouse in one transaction.
"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, ValidationError

from apps.inventory.stock import services as stock_services
from apps.invoices import rules
from apps.invoices import services as invoice_services
from apps.pricing.currencies.conversion import convert_to_irr

from . import selectors

_NOT_DEFINED = "این کالا در فروشگاه فروشنده تعریف نشده است."
_INACTIVE = "این کالا در فروشگاه غیرفعال است."
_NO_PRICE = "قیمت فروش ثبت نشده است."
_NOT_WHOLE = (
    "قیمت فروش در ارز پایه باید عدد صحیح ریال باشد."
)


REFERENCE_TYPE = "invoices.invoice"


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


def _error(field, message):
    return ValidationError({field: [message]})


def _read_lines(rows):
    """Turn the variant ids of the body into variants."""
    ids = {row["variant_id"] for row in rows}
    variants = selectors.find_variants(ids)
    lines, errors = [], []
    for number, row in enumerate(rows, start=1):
        variant = variants.get(row["variant_id"])
        if variant is None:
            errors.append(f"ردیف {number}: کالا پیدا نشد.")
            continue
        line = {"variant": variant, "quantity": row["quantity"]}
        if "discount_amount" in row:
            line["discount_amount"] = row["discount_amount"]
        lines.append(line)
    if errors:
        raise ValidationError({"lines": errors})
    return lines


def _messages(detail):
    if isinstance(detail, dict):
        detail = [text for texts in detail.values() for text in texts]
    return " ".join(str(text) for text in detail)


def _take_line(actor, invoice, line):
    """Take one line out of the stock; return an error text or None."""
    try:
        stock_services.apply_movement(
            actor=actor,
            warehouse=invoice.warehouse,
            variant=line.variant,
            owner=invoice.store,
            kind=stock_services.KIND_SALE_OUT,
            change=-line.quantity,
            reference_type=REFERENCE_TYPE,
            reference_id=str(invoice.pk),
            from_locations=True,
        )
    except ValidationError as exc:
        return f"ردیف {line.position}: {_messages(exc.detail)}"
    return None


def _take_stock(actor, invoice):
    """Take every line out of the warehouse; report all the errors.

    The lines go in the order of variant_id, so two sales at the same
    time lock the stock rows in the same order.
    """
    lines = invoice.lines.select_related("variant").order_by(
        "variant_id", "position"
    )
    errors = []
    for line in lines:
        text = _take_line(actor, invoice, line)
        if text is not None:
            errors.append((line.position, text))
    if errors:
        errors.sort()
        raise ValidationError({"lines": [text for _, text in errors]})


def create_sale_invoice(*, actor, store, data):
    """Sell over the counter from a warehouse of the store.

    data has warehouse_id and lines (variant_id, quantity and an
    optional discount_amount), and an optional party_id and note. The
    price always comes from the server. The invoice and the stock
    change happen together: one short line cancels the whole sale.
    No permission check here.
    """
    warehouse = selectors.find_warehouse(store, data["warehouse_id"])
    if warehouse is None:
        raise _error("warehouse_id", "انبار پیدا نشد.")
    party = None
    party_id = data.get("party_id")
    if party_id is not None:
        party = selectors.find_customer(store, party_id)
        if party is None:
            raise _error("party_id", "مشتری پیدا نشد.")
    now = timezone.now()
    with transaction.atomic():
        lines = price_lines(store, _read_lines(data["lines"]), at=now)
        invoice = invoice_services.issue_invoice(
            actor=actor,
            kind=rules.KIND_SALE,
            store=store,
            warehouse=warehouse,
            party=party,
            lines=lines,
            note=data.get("note", ""),
            issued_at=now,
        )
        _take_stock(actor, invoice)
    return invoice