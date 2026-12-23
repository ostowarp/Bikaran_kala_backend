"""Cancel an online order: void the invoice, return the stock, refund.

Only the buyer of the order may cancel it, and only while no Tipax
parcel of it is waiting or registered. It is all one transaction: if a
line cannot go back or the refund fails, nothing is changed. A second
cancel of the same order changes nothing. There is no permission check
here: the buyer only has to be logged in.
"""
from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.audit import log_event
from apps.inventory.stock import services as stock_services
from apps.invoices import rules
from apps.invoices.models import Invoice
from apps.invoices.sales import services as sale_services
from apps.pricing.models import TipaxShipment

from .errors import ShipmentStarted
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
        invoice = (
            Invoice.objects.select_for_update()
            .filter(kind=rules.KIND_ONLINE, buyer=buyer, pk=invoice_id)
            .first()
        )
        if invoice is None:
            raise NotFound()
        if invoice.status == rules.STATUS_VOID:
            return invoice, False
        if TipaxShipment.objects.filter(
            invoice=invoice, status__in=BLOCKING
        ).exists():
            raise ShipmentStarted()
        gateway = get_gateway()
        _return_stock(buyer, invoice)
        reference = gateway.refund(invoice.total, f"invoice-{invoice.pk}")
        invoice.status = rules.STATUS_VOID
        invoice.save(update_fields=["status"])
        log_event(
            action=CANCELLED,
            actor=buyer,
            target=invoice,
            metadata={
                "number": invoice.number,
                "total": invoice.total,
                "gateway": gateway.name,
                "refund_reference": reference,
            },
        )
    return invoice, True