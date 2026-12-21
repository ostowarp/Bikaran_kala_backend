"""Check a pending Tipax shipment by asking Tipax about it.

A lost answer leaves a row pending. Here we ask Tipax by our own trace
code. An empty answer proves nothing, so the row stays pending. Only a
record with our trace code and a good tracking code registers the row.
"""

from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.core.audit import log_event
from apps.pricing.models import TipaxShipment

from . import shipment_selectors as selectors
from .errors import TipaxBadResponseError
from .shipment_services import _make_client, _metadata

SHIPMENT_REFRESHED = "pricing.tipax_shipment_refreshed"
TRACKING_MAX_LENGTH = 64
MSG_NO_SHIPMENT = "برای این فاکتور مرسوله‌ای ثبت نشده است."


def refresh_shipment(*, store, invoice, actor=None, client=None):
    """Ask Tipax about the pending shipment and return the row.

    A row that is not pending is returned as it is. A row is changed
    only when Tipax shows one record with our trace code.
    """
    shipment = selectors.latest_shipment(invoice, store)
    if shipment is None:
        raise NotFound(MSG_NO_SHIPMENT)
    if shipment.status != TipaxShipment.Status.PENDING:
        return shipment
    if client is None:
        client = _make_client()
    code = shipment.secondary_trace_code
    data = client.get_tracking_by_secondary(code)
    tracking = _read_tracking_code(data, code)
    if tracking is None:
        return shipment
    return _mark_registered(shipment, tracking, actor)


def _records(data):
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return data
    raise TipaxBadResponseError()


def _read_tracking_code(data, code):
    """The tracking code of our record, or None when Tipax has none."""
    mine = [
        item
        for item in _records(data)
        if isinstance(item, dict)
        and item.get("secondaryTraceCode") == code
    ]
    if not mine:
        return None
    if len(mine) > 1:
        raise TipaxBadResponseError()
    tracking = mine[0].get("trackingCode")
    if not isinstance(tracking, str):
        raise TipaxBadResponseError()
    tracking = tracking.strip()
    if not tracking or len(tracking) > TRACKING_MAX_LENGTH:
        raise TipaxBadResponseError()
    return tracking


def _mark_registered(shipment, tracking, actor):
    with transaction.atomic():
        changed = TipaxShipment.objects.filter(
            pk=shipment.pk, status=TipaxShipment.Status.PENDING
        ).update(
            status=TipaxShipment.Status.REGISTERED,
            tracking_code=tracking,
            updated_at=timezone.now(),
        )
        if changed:
            log_event(
                action=SHIPMENT_REFRESHED,
                actor=actor,
                store=shipment.store,
                target=shipment,
                metadata=_metadata(shipment, tracking_code=tracking),
            )
    shipment.refresh_from_db()
    return shipment
# END_OF_FILE