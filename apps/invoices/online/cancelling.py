"""Cancel an online order: void the invoice, return the stock, refund.

The buyer of the order may cancel it. So may a seller: when other
sellers have goods in the order he cancels only his own lines, as the
last seller he cancels the whole order; the view checks his permission. It
works only while no Tipax parcel of it is waiting or registered. It is
all one transaction: if a line cannot go back or the refund fails,
nothing is changed. A second cancel of the same order changes nothing.
"""
from django.db import transaction
from django.db.models import Exists, OuterRef
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.audit import log_event
from apps.discounts.coupon_services import revoke_coupon_redemption
from apps.discounts.models import CouponRedemption
from apps.inventory.stock import services as stock_services
from apps.invoices import rules
from apps.invoices.models import Invoice, InvoiceLine, InvoiceLineCancel
from apps.invoices.sales import services as sale_services
from apps.pricing.models import TipaxShipment

from .errors import ShipmentStarted
from .gateway import get_gateway

CANCELLED = "invoice.online_cancelled"
PART_CANCELLED = "invoice.online_part_cancelled"
BLOCKING = (TipaxShipment.Status.PENDING, TipaxShipment.Status.REGISTERED)


def _return_line(actor, invoice, line):
    """Put one line back into its seller stock; return an error or None."""
    try:
        stock_services.apply_movement(
            actor=actor,
            warehouse=line.warehouse,
            variant=line.variant,
            owner=line.seller_store,
            kind=stock_services.KIND_SALE_RETURN,
            change=line.quantity,
            reference_type=sale_services.REFERENCE_TYPE,
            reference_id=str(invoice.pk),
        )
    except ValidationError as exc:
        text = sale_services._messages(exc.detail)
        return f"ردیف {line.position}: {text}"
    return None


def _active_lines(invoice):
    """The lines that still hold goods: not cancelled one by one."""
    return invoice.lines.filter(variant__isnull=False, cancel__isnull=True)


def _return_stock(actor, invoice, lines=None):
    """Put the lines back (all active ones); report all the errors.

    The lines go in the order of the lock in placing (warehouse,
    variant, seller), so two orders never wait for each other in a
    circle.
    """
    if lines is None:
        lines = _active_lines(invoice)
    lines = (
        lines.select_related("variant", "warehouse", "seller_store")
        .order_by(
            "warehouse_id", "variant_id", "seller_store_id", "position"
        )
    )
    errors = []
    for line in lines:
        text = _return_line(actor, invoice, line)
        if text is not None:
            errors.append((line.position, text))
    if errors:
        errors.sort()
        raise ValidationError({"lines": [text for _, text in errors]})


def _lock_online(*conditions, **filters):
    """Lock one online invoice; a missing one is a 404."""
    invoice = (
        Invoice.objects.select_for_update()
        .filter(*conditions, kind=rules.KIND_ONLINE, **filters)
        .first()
    )
    if invoice is None:
        raise NotFound()
    return invoice


def _others_hold_goods(invoice, store):
    """True if a seller other than this store still has goods."""
    return _active_lines(invoice).exclude(seller_store=store).exists()


def _revoke_coupons(invoice):
    """Give back the coupon usage of the whole order."""
    for redemption in CouponRedemption.objects.filter(invoice=invoice):
        revoke_coupon_redemption(redemption)


def _cancel_locked(invoice, *, actor, by, store=None):
    """The steps after the lock; call it inside the transaction."""
    if invoice.status == rules.STATUS_VOID:
        return invoice, False
    _require_no_parcel(invoice)
    gateway = get_gateway()
    _return_stock(actor, invoice)
    _revoke_coupons(invoice)
    amount = invoice.total - invoice.refunded_total
    reference = gateway.refund(amount, f"invoice-{invoice.pk}")
    invoice.status = rules.STATUS_VOID
    invoice.refunded_total = invoice.total
    invoice.save(update_fields=["status", "refunded_total"])
    log_event(
        action=CANCELLED,
        actor=actor,
        store=store,
        target=invoice,
        metadata={
            "number": invoice.number,
            "total": invoice.total,
            "amount": amount,
            "gateway": gateway.name,
            "refund_reference": reference,
            "by": by,
        },
    )
    return invoice, True


def cancel_order(*, buyer, invoice_id):
    """Cancel one order of the buyer; return (invoice, refunded).

    A missing order, or the order of another buyer, is a 404. An order
    that is already void is returned as it is, with refunded False and
    no second refund. A Tipax parcel that is waiting or registered
    stops the cancel (409). Otherwise, in one transaction, the invoice
    is locked, the goods go back to the stock, the gateway gives the
    money back (502 when it fails) and the invoice becomes void.
    """
    with transaction.atomic():
        invoice = _lock_online(buyer=buyer, pk=invoice_id)
        return _cancel_locked(invoice, actor=buyer, by="buyer")


def _require_no_parcel(invoice, store=None):
    """A waiting or registered Tipax parcel stops the cancel (409).

    With a store, only the parcel of that store counts.
    """
    parcels = TipaxShipment.objects.filter(
        invoice=invoice, status__in=BLOCKING
    )
    if store is not None:
        parcels = parcels.filter(store=store)
    if parcels.exists():
        raise ShipmentStarted()


def _cancel_part(invoice, *, actor, store):
    """Cancel the lines of one store; their price and shipping go back."""
    _require_no_parcel(invoice, store=store)
    gateway = get_gateway()
    lines = _active_lines(invoice).filter(seller_store=store)
    rows = list(lines.order_by("position"))
    _return_stock(actor, invoice, lines)
    amount = sum(line.line_total + line.shipping_share for line in rows)
    reference = gateway.refund(
        amount, f"invoice-{invoice.pk}-store-{store.pk}"
    )
    for line in rows:
        InvoiceLineCancel.objects.create(
            line=line,
            invoice=invoice,
            store=store,
            actor=actor,
            amount=line.line_total + line.shipping_share,
        )
    invoice.refunded_total += amount
    invoice.save(update_fields=["refunded_total"])
    log_event(
        action=PART_CANCELLED,
        actor=actor,
        store=store,
        target=invoice,
        metadata={
            "number": invoice.number,
            "amount": amount,
            "gateway": gateway.name,
            "refund_reference": reference,
            "lines": [line.position for line in rows],
        },
    )
    return invoice, True


def cancel_store_order(*, store, actor, invoice_id):
    """Cancel the goods of one seller; return (invoice, refunded).

    The order must have a line of this store, else it is a 404. If
    other sellers still have goods in it, only the lines of this store
    are cancelled and only their price goes back. If he is the last
    seller, the whole order is cancelled as in cancel_order, with the
    rest of the money. A store with nothing left changes nothing. The
    view checks the permission of the actor.
    """
    sold = InvoiceLine.objects.filter(
        invoice=OuterRef("pk"), seller_store=store
    )
    with transaction.atomic():
        invoice = _lock_online(Exists(sold), pk=invoice_id)
        if invoice.status == rules.STATUS_VOID:
            return invoice, False
        mine = _active_lines(invoice).filter(seller_store=store)
        if not mine.exists():
            return invoice, False
        if _others_hold_goods(invoice, store):
            return _cancel_part(invoice, actor=actor, store=store)
        return _cancel_locked(
            invoice, actor=actor, by="store", store=store
        )


def cancel_platform_order(*, actor, invoice_id):
    """Cancel any online order for the platform: (invoice, refunded).

    A missing order is a 404. An order with the goods of several
    sellers is cancelled as a whole. The rest is as in cancel_order.
    The view checks the permission of the actor.
    """
    with transaction.atomic():
        invoice = _lock_online(pk=invoice_id)
        return _cancel_locked(invoice, actor=actor, by="platform")