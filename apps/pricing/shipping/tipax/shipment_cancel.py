"""Cancel a registered Tipax shipment of an online invoice.

Tipax is asked first, outside any transaction. The row becomes
cancelled only after Tipax accepted the cancel. A refused or lost
answer leaves the row as it was, so nobody has to guess.
"""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.core.audit import log_event
from apps.pricing.models import TipaxShipment

from . import shipment_selectors as selectors
from .shipment_refresh import MSG_NO_SHIPMENT
from .shipment_services import (
    TipaxShipmentConflictError,
    _make_client,
    _metadata,
)

SHIPMENT_CANCELLED = "pricing.tipax_shipment_cancelled"

MSG_CANCEL_PENDING = (
    "مرسوله هنوز کد رهگیری ندارد؛ ابتدا وضعیت آن را بررسی کنید."
)
MSG_CANCEL_NOT_REGISTERED = "مرسوله ثبت‌شده‌ای برای لغو وجود ندارد."


def cancel_shipment(*, store, invoice, actor=None, client=None):
    """Cancel the newest shipment at Tipax and return the row.

    Only a registered row is cancelled. A cancelled row is returned as
    it is. A pending or failed row is a conflict and Tipax is not
    called. If Tipax refuses or does not answer, the row is unchanged.
    """
    shipment = selectors.latest_shipment(invoice, store)
    if shipment is None:
        raise NotFound(MSG_NO_SHIPMENT)
    status = shipment.status
    if status == TipaxShipment.Status.CANCELLED:
        return shipment
    if status == TipaxShipment.Status.PENDING:
        raise TipaxShipmentConflictError(MSG_CANCEL_PENDING)
    if status != TipaxShipment.Status.REGISTERED:
        raise TipaxShipmentConflictError(MSG_CANCEL_NOT_REGISTERED)
    if client is None:
        client = _make_client()
    client.cancel_parcel(shipment.tracking_code)
    return _mark_cancelled(shipment, actor)


def _mark_cancelled(shipment, actor):
    with transaction.atomic():
        changed = TipaxShipment.objects.filter(
            pk=shipment.pk, status=TipaxShipment.Status.REGISTERED
        ).update(
            status=TipaxShipment.Status.CANCELLED,
            updated_at=timezone.now(),
        )
        if changed:
            log_event(
                action=SHIPMENT_CANCELLED,
                actor=actor,
                store=shipment.store,
                metadata=_metadata(
                    shipment, tracking_code=shipment.tracking_code
                ),
            )
    shipment.refresh_from_db()
    return shipment
# END_OF_FILE