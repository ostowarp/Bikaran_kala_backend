"""Place an online order: invoice, stock and payment in one transaction.

The buyer sends the rows, the receiver and the total he agreed to. The
server prices the rows again under the stock lock. If the total of the
invoice is not the agreed one, or one row is short, or the gateway
refuses, nothing is saved. There is no permission check here: the buyer
only has to be logged in.
"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.audit import log_event
from apps.discounts import coupon_services
from apps.inventory.stock import services as stock_services
from apps.invoices import rules
from apps.invoices import services as invoice_services
from apps.invoices.sales import services as sale_services

from . import selectors, services
from .errors import PriceChanged
from .gateway import get_gateway

PAID = "invoice.online_paid"


def _take_line(actor, invoice, line):
    """Take one line out of its seller stock; return an error or None."""
    try:
        stock_services.apply_movement(
            actor=actor,
            warehouse=line.warehouse,
            variant=line.variant,
            owner=line.seller_store,
            kind=stock_services.KIND_SALE_OUT,
            change=-line.quantity,
            reference_type=sale_services.REFERENCE_TYPE,
            reference_id=str(invoice.pk),
            from_locations=True,
        )
    except ValidationError as exc:
        text = sale_services._messages(exc.detail)
        return f"ردیف {line.position}: {text}"
    return None


def _take_stock(actor, invoice):
    """Take every line out of the stock; report all the errors.

    The lines go in the order of warehouse, variant and seller, the
    order of the lock, so two orders never wait for each other in a
    circle.
    """
    lines = (
        invoice.lines.filter(variant__isnull=False)
        .select_related("variant", "warehouse", "seller_store")
        .order_by(
            "warehouse_id", "variant_id", "seller_store_id", "position"
        )
    )
    errors = []
    for line in lines:
        text = _take_line(actor, invoice, line)
        if text is not None:
            errors.append((line.position, text))
    if errors:
        errors.sort()
        raise ValidationError({"lines": [text for _, text in errors]})


def place_checkout(*, buyer, receiver, rows, expected_total, at=None, coupon_code=None):
    """Pay for an online order and save it; return (invoice, reference).

    rows and receiver are the same as in preview_checkout, and
    expected_total is the total of rials the buyer saw. The gateway is
    chosen first: with none switched on nothing is locked (503). Then
    in one transaction the stock is locked, the rows are priced again,
    the invoice is issued, the total is compared (409), the goods are
    taken out of the stock and the gateway is charged (402).
    """
    gateway = get_gateway()
    at = at or timezone.now()
    with transaction.atomic():
        lines = services.prepare_lines(rows, at, selectors.lock_seller_stock, coupon_code, buyer)
        invoice = invoice_services.issue_invoice(
            actor=buyer,
            kind=rules.KIND_ONLINE,
            lines=lines,
            buyer=buyer,
            receiver=receiver,
            payment_method=gateway.name,
            issued_at=at,
            prices_include_tax=invoice_services.ONLINE_PRICES_INCLUDE_TAX,
            charge_shipping=True,
        )
        if invoice.total != expected_total:
            raise PriceChanged()
        _take_stock(buyer, invoice)

        # Apply coupon to invoice (record redemption)
        if coupon_code:
            subtotal = sum(line.get("line_total", line["unit_price"] * line["quantity"]) for line in lines)
            coupon, discount_amount = coupon_services.validate_and_calculate_coupon(
                coupon_code, buyer, lines, subtotal, at
            )
            coupon_services.apply_coupon(buyer, invoice, coupon, discount_amount, at)

        reference = gateway.charge(invoice.total, f"invoice-{invoice.pk}")
        log_event(
            action=PAID,
            actor=buyer,
            target=invoice,
            metadata={
                "number": invoice.number,
                "total": invoice.total,
                "gateway": gateway.name,
                "payment_reference": reference,
            },
        )
    return invoice, reference