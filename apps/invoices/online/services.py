"""Price and preview of an online order.

The buyer sends the variant, the seller store and the quantity of each
row. The server finds the price of every line and the warehouse that
holds the goods. Nothing is saved and no stock is locked here.
"""
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.catalog.models import CatalogProduct
from apps.discounts import coupon_services, coupon_selectors
from apps.discounts.models import Coupon
from apps.invoices import rules
from apps.invoices import services as invoice_services
from apps.invoices.sales import services as sale_services
from apps.sellers.models import SellerStatus
from apps.stores.models import StoreStatus

from . import selectors

_NO_VARIANT = "کالا پیدا نشد."
_NO_STORE = "فروشگاه فروشنده پیدا نشد."
_VARIANT_OFF = "این کالا غیرفعال است."
_STORE_OFF = "فروشگاه فروشنده فعال نیست."
_NOT_ONLINE = "این کالا برای فروش آنلاین عرضه نشده است."
_NO_STOCK = "موجودی هیچ انباری برای این تعداد کافی نیست."


def _problem(variant, store):
    """Why a row cannot be sold; None when it can."""
    if variant is None:
        return _NO_VARIANT
    if store is None:
        return _NO_STORE
    product = variant.product
    if (
        not variant.is_active
        or not product.is_active
        or product.status != CatalogProduct.Status.APPROVED
    ):
        return _VARIANT_OFF
    if store.status != StoreStatus.ACTIVE:
        return _STORE_OFF
    if store.seller.status != SellerStatus.ACTIVE:
        return _STORE_OFF
    return None


def _screen(rows):
    """Turn the rows into lines; a row that cannot be sold is None."""
    variants = selectors.find_variants({r["variant_id"] for r in rows})
    stores = selectors.find_stores({r["seller_store_id"] for r in rows})
    offline = selectors.list_offline_offers(
        {r["seller_store_id"] for r in rows},
        {r["variant_id"] for r in rows},
    )
    lines, errors = [], []
    for number, row in enumerate(rows, start=1):
        variant = variants.get(row["variant_id"])
        store = stores.get(row["seller_store_id"])
        text = _problem(variant, store)
        if text is None and (store.pk, variant.pk) in offline:
            text = _NOT_ONLINE
        if text is not None:
            errors.append(f"ردیف {number}: {text}")
            lines.append(None)
            continue
        lines.append(
            {
                "variant": variant,
                "seller_store": store,
                "quantity": row["quantity"],
            }
        )
    return lines, errors


def _price(lines, at):
    """Give every line its server price, one seller at a time.

    The lines keep their places, so the row numbers stay the same.
    """
    groups = {}
    for index, line in enumerate(lines):
        if line is not None:
            groups.setdefault(line["seller_store"].pk, []).append(index)
    priced, errors = list(lines), []
    for indexes in groups.values():
        store = lines[indexes[0]]["seller_store"]
        try:
            result = sale_services.price_lines(
                store,
                [lines[i] for i in indexes],
                at=at,
                numbers=[i + 1 for i in indexes],
            )
        except ValidationError as exc:
            errors.extend(str(text) for text in exc.detail["lines"])
            continue
        for index, line in zip(indexes, result):
            priced[index] = line
    return priced, errors


def _discount(lines, at):
    """Give every line the automatic marketplace discount.

    The unit discount is floor(unit_price * percent / 100), the same
    as the price in the catalog; the line discount is quantity times it.
    A line with a bad quantity is left as it is.
    """
    percents = selectors.list_marketplace_percents(
        {line["seller_store"].pk for line in lines},
        {line["variant"].pk for line in lines},
        at,
    )
    result = []
    for line in lines:
        key = (line["seller_store"].pk, line["variant"].pk)
        quantity = sale_services._row_quantity(line)
        if key not in percents or quantity is None:
            result.append(line)
            continue
        unit = line["unit_price"] * percents[key] // 100
        amount = rules.round_rial(quantity * unit)
        result.append({**line, "discount_amount": int(amount)})
    return result


def _line_total(line):
    """Total amount of a pipeline line, in whole rials."""
    return int(line["unit_price"]) * int(line["quantity"])


def _apply_coupon(lines, coupon_code, buyer, at):
    """Apply coupon discount to applicable lines."""
    if not coupon_code:
        return lines

    # Calculate subtotal before coupon (after automatic discounts)
    subtotal = sum(_line_total(line) for line in lines)

    try:
        coupon, discount_amount = coupon_services.validate_and_calculate_coupon(
            coupon_code, buyer, lines, subtotal, at
        )
    except coupon_services.CouponError as exc:
        raise ValidationError({"coupon": str(exc)})

    # Distribute coupon discount proportionally among applicable lines
    applicable_lines = coupon_selectors._get_applicable_lines(coupon, lines)
    applicable_total = sum(_line_total(line) for line in applicable_lines)

    if applicable_total == 0:
        return lines

    result = []
    remaining_discount = discount_amount
    for i, line in enumerate(lines):
        if line in applicable_lines:
            if i == len(lines) - 1 or lines[i + 1] not in applicable_lines:
                # Last applicable line gets the remainder
                line_discount = remaining_discount
            else:
                share = _line_total(line) / applicable_total
                line_discount = rules.round_rial(discount_amount * share)
                remaining_discount -= line_discount
            result.append({**line, "coupon_discount_amount": int(line_discount)})
        else:
            result.append(line)
    return result


def _free_stock(items):
    """Free quantity of each seller as {seller: {(warehouse, variant): n}}."""
    free, meta = {}, {}
    for item in items:
        seller_free = free.setdefault(item.owner_id, {})
        seller_free[(item.warehouse_id, item.variant_id)] = item.quantity
        meta[item.warehouse_id] = item.warehouse
    return free, meta


def _assign_warehouses(lines, items):
    """Give every line the warehouse that holds the whole quantity.

    Goods of one seller are never counted for another seller. A line
    with a bad quantity is left as it is; the invoice rules report it.
    """
    free, meta = _free_stock(items)
    result, errors = [], []
    for number, line in enumerate(lines, start=1):
        quantity = sale_services._row_quantity(line)
        if quantity is None:
            # Invalid quantity: report it as a validation error
            errors.append(f"ردیف {number}: کمية نامعتبر است.")
            continue
        variant_id = line["variant"].pk
        seller_free = free.get(line["seller_store"].pk, {})
        found = sale_services._pick_warehouse(
            seller_free, meta, variant_id, quantity
        )
        if found is None:
            errors.append(f"ردیف {number}: {_NO_STOCK}")
            continue
        seller_free[(found, variant_id)] -= quantity
        result.append({**line, "warehouse": meta[found]})
    if errors:
        raise ValidationError({"lines": errors})
    return result


def prepare_lines(rows, at, read_stock, coupon_code=None, buyer=None):
    """Check, price, discount and place the rows; return lines for an invoice.

    read_stock is the selector that reads the stock: the preview only
    reads it, the real order locks it. Nothing else differs.
    """
    lines, errors = _screen(rows)
    lines, price_errors = _price(lines, at)
    errors.extend(price_errors)
    if errors:
        raise ValidationError({"lines": errors})
    lines = _discount(lines, at)
    lines = _apply_coupon(lines, coupon_code, buyer, at)
    items = read_stock(
        {line["seller_store"].pk for line in lines},
        {line["variant"].pk for line in lines},
    )
    return _assign_warehouses(lines, items)


def preview_checkout(*, buyer, receiver, rows, at=None, coupon_code=None):
    """Price an online order and return (lines, totals); save nothing.

    Every row is a dict with variant_id, seller_store_id and quantity.
    A bad row is reported together with the others as
    {"lines": ["row N: ..."]}; the rows that cannot be sold come first,
    then the price errors, then the stock errors.
    """
    at = at or timezone.now()
    lines = prepare_lines(rows, at, selectors.list_seller_stock, coupon_code, buyer)
    return invoice_services.preview_online_invoice(
        buyer=buyer, receiver=receiver, lines=lines, at=at
    )