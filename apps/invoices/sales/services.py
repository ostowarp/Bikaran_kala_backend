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


def price_lines(store, lines, *, at=None, numbers=None):
    """Give every line the sale price of the store, in whole rials.

    A line is a dict with variant, quantity and discount_amount. The
    result has the same lines in the same order, each with unit_price.
    The price is always read from the server; a unit_price that came
    with the line is replaced.

    Every bad line is reported together as {"lines": ["row N: ..."]}.
    A line that has no variant (or is not a dict) is returned as it is,
    because issue_invoice judges the shape of the lines. So a price
    error is reported before a quantity error.

    numbers gives the row number of each line for the error texts,
    when the lines are a part of a longer list.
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
    for index, raw in enumerate(lines):
        number = index + 1 if numbers is None else numbers[index]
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


_MANUAL_FIELDS = (
    "name",
    "quantity",
    "unit_price",
    "unit_name",
    "tax_percent",
)


def _read_lines(store, rows):
    """Turn the variant and warehouse ids of the body into objects.

    A manual line (a service) has a name and no variant; it goes on
    with its own fields.
    """
    ids = {row["variant_id"] for row in rows if "variant_id" in row}
    variants = selectors.find_variants(ids)
    warehouse_ids = {
        row["warehouse_id"]
        for row in rows
        if row.get("warehouse_id") is not None
    }
    warehouses = selectors.find_warehouses(store, warehouse_ids)
    lines, errors = [], []
    for number, row in enumerate(rows, start=1):
        if "name" in row:
            lines.append(
                {key: row[key] for key in _MANUAL_FIELDS if key in row}
            )
            continue
        variant = variants.get(row["variant_id"])
        if variant is None:
            errors.append(f"ردیف {number}: کالا پیدا نشد.")
            continue
        warehouse = None
        if row.get("warehouse_id") is not None:
            warehouse = warehouses.get(row["warehouse_id"])
            if warehouse is None:
                errors.append(f"ردیف {number}: انبار پیدا نشد.")
                continue
        line = {
            "variant": variant,
            "quantity": row["quantity"],
            "warehouse": warehouse,
        }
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
            warehouse=line.warehouse,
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

    The lines go in the order of warehouse_id and variant_id, so two
    sales at the same time lock the stock rows in the same order.
    """
    lines = (
        invoice.lines.filter(variant__isnull=False)
        .select_related("variant", "warehouse")
        .order_by("warehouse_id", "variant_id", "position")
    )
    errors = []
    for line in lines:
        text = _take_line(actor, invoice, line)
        if text is not None:
            errors.append((line.position, text))
    if errors:
        errors.sort()
        raise ValidationError({"lines": [text for _, text in errors]})


def _row_quantity(line):
    """Quantity of a raw line, or None when it is not a valid number."""
    try:
        return rules.clean_quantity(line["quantity"])
    except rules.InvoiceRuleError:
        return None


def _pick_warehouse(free, meta, variant_id, quantity):
    """The warehouse that holds the whole quantity; None when none does.

    The default warehouse wins, then the larger stock, then the
    smaller id.
    """
    best = None
    for (warehouse_id, item_variant), amount in free.items():
        if item_variant != variant_id or amount < quantity:
            continue
        rank = (not meta[warehouse_id].is_default, -amount, warehouse_id)
        if best is None or rank < best[0]:
            best = (rank, warehouse_id)
    return None if best is None else best[1]


def _assign_warehouses(store, lines):
    """Give every line without a warehouse a warehouse of the store.

    The stock is locked first. The lines that name a warehouse keep
    their goods, then each other line takes a warehouse that holds the
    whole quantity. A line that fits nowhere is reported by its number.
    A line with a bad quantity is left as it is for issue_invoice.
    A manual line has no goods and no stock; it is left as it is too.
    """
    goods = [line for line in lines if "variant" in line]
    if not goods:
        return list(lines)
    items = selectors.lock_store_stock(
        store, {line["variant"].pk for line in goods}
    )
    free = {(i.warehouse_id, i.variant_id): i.quantity for i in items}
    meta = {i.warehouse_id: i.warehouse for i in items}
    for line in lines:
        warehouse = line.get("warehouse")
        quantity = _row_quantity(line)
        if warehouse is None or quantity is None:
            continue
        key = (warehouse.pk, line["variant"].pk)
        if key in free:
            free[key] -= quantity
    result, errors = [], []
    for number, line in enumerate(lines, start=1):
        quantity = _row_quantity(line)
        if (
            "variant" not in line
            or line.get("warehouse") is not None
            or quantity is None
        ):
            result.append(line)
            continue
        variant_id = line["variant"].pk
        found = _pick_warehouse(free, meta, variant_id, quantity)
        if found is None:
            errors.append(
                f"ردیف {number}: موجودی هیچ انباری "
                "برای این تعداد کافی نیست."
            )
            continue
        free[(found, variant_id)] -= quantity
        result.append({**line, "warehouse": meta[found]})
    if errors:
        raise ValidationError({"lines": errors})
    return result


def create_sale_invoice(*, actor, store, data):
    """Sell over the counter from a warehouse of the store.

    data has lines (variant_id, quantity, an optional discount_amount
    and an optional warehouse_id) and an optional party_id and note.
    A line without a warehouse gets one by the rule of the stock. The
    price always comes from the server. The invoice and the stock
    change happen together: one short line cancels the whole sale.
    No permission check here.
    """
    party = None
    party_id = data.get("party_id")
    if party_id is not None:
        party = selectors.find_customer(store, party_id)
        if party is None:
            raise _error("party_id", "مشتری پیدا نشد.")
    now = timezone.now()
    with transaction.atomic():
        lines = price_lines(
            store, _read_lines(store, data["lines"]), at=now
        )
        lines = _assign_warehouses(store, lines)
        invoice = invoice_services.issue_invoice(
            actor=actor,
            kind=rules.KIND_SALE,
            store=store,
            party=party,
            lines=lines,
            note=data.get("note", ""),
            issued_at=now,
        )
        _take_stock(actor, invoice)
    return invoice