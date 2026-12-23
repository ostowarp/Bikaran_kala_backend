"""Cancel an online order: void the invoice, return the stock, refund.

The buyer of the order may cancel it. So may the one seller of an order
that has goods of no other seller; the view checks his permission. It
works only while no Tipax parcel of it is waiting or registered. It is
all one transaction: if a line cannot go back or the refund fails,
nothing is changed. A second cancel of the same order changes nothing.
"""
from django.db import transaction
from django.db.models import Exists, OuterRef
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.audit import log_event
from apps.inventory.stock import services as stock_services
from apps.invoices import rules
from apps.invoices.models import Invoice, InvoiceLine
from apps.invoices.sales import services as sale_services
from apps.pricing.models import TipaxShipment

from .errors import MultiSellerOrder, ShipmentStarted
from .gateway import get_gateway

CANCELLED = "invoice.online_cancelled"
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


def _return_stock(actor, invoice):
    """Put every line back; report all the errors.

    The lines go in the order of the lock in placing (warehouse,
    variant, seller), so two orders never wait for each other in a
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


def _require_one_seller(invoice):
    """A seller may cancel only an order with the goods of one seller."""
    sellers = (
        invoice.lines.filter(variant__isnull=False)
        .order_by()
        .values("seller_store_id")
        .distinct()
        .count()
    )
    if sellers > 1:
        raise MultiSellerOrder()


def _cancel_locked(invoice, *, actor, by, store=None):
    """The steps after the lock; call it inside the transaction."""
    if invoice.status == rules.STATUS_VOID:
        return invoice, False
    if TipaxShipment.objects.filter(
        invoice=invoice, status__in=BLOCKING
    ).exists():
        raise ShipmentStarted()
    gateway = get_gateway()
    _return_stock(actor, invoice)
    reference = gateway.refund(invoice.total, f"invoice-{invoice.pk}")
    invoice.status = rules.STATUS_VOID
    invoice.save(update_fields=["status"])
    log_event(
        action=CANCELLED,
        actor=actor,
        store=store,
        target=invoice,
        metadata={
            "number": invoice.number,
            "total": invoice.total,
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


def cancel_store_order(*, store, actor, invoice_id):
    """Cancel an order for its one seller; return (invoice, refunded).

    The order must have a line of this store, else it is a 404. If it
    has the goods of more than one seller the answer is 409 and nothing
    changes: a part cancel is not made yet. The rest is as in
    cancel_order. The view checks the permission of the actor.
    """
    sold = InvoiceLine.objects.filter(
        invoice=OuterRef("pk"), seller_store=store
    )
    with transaction.atomic():
        invoice = _lock_online(Exists(sold), pk=invoice_id)
        if invoice.status != rules.STATUS_VOID:
            _require_one_seller(invoice)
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