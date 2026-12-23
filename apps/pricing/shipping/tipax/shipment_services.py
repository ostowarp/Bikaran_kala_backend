"""Register one Tipax shipment of one store for an online invoice.

A pending row is saved before the call to Tipax. The call is made
outside any transaction. If the answer is lost, the row stays pending
and nothing is sent again until a person has checked it.
"""

from django.conf import settings
from django.db import IntegrityError, transaction
from rest_framework.exceptions import APIException, ValidationError

from apps.core.audit import log_event
from apps.invoices.models import Invoice
from apps.invoices.rules import STATUS_VOID
from apps.pricing.models import TipaxSettings, TipaxShipment

from . import shipment_rules as rules
from . import shipment_selectors as selectors
from .city_selectors import resolve_tipax_city
from .client import TipaxClient
from .errors import (
    TipaxAuthError,
    TipaxError,
    TipaxNotConfiguredError,
    TipaxRequestRejectedError,
)
from .locations_services import SETTINGS_ID, _snapshot

SHIPMENT_REGISTERED = "pricing.tipax_shipment_registered"
SHIPMENT_FAILED = "pricing.tipax_shipment_failed"

REQUIRED_OPTIONS = (
    "service_id",
    "payment_type",
    "pickup_type",
    "distribution_type",
    "package_content_id",
    "pack_type",
    "origin_latitude",
    "origin_longitude",
)

MSG_VOID = "فاکتور باطل شده است."
MSG_PENDING = (
    "وضعیت ثبت قبلی نامعلوم است. "
    "ابتدا باید آن را بررسی کرد."
)
MSG_BUSY = "ثبت مرسوله در حال انجام است."
MSG_NO_ORIGIN_ADDRESS = "آدرس انبار مبدأ خالی است."
MSG_NO_DESTINATION_ADDRESS = "آدرس تحویل فاکتور خالی است."
MSG_NO_RECEIVER_NAME = "نام گیرنده خالی است."
LABEL_SENDER = "شماره موبایل فرستنده"
LABEL_RECEIVER = "شماره موبایل گیرنده"


class TipaxShipmentConflictError(APIException):
    status_code = 409
    default_detail = MSG_PENDING
    default_code = "tipax_shipment_conflict"


def register_shipment(*, store, invoice, options, actor=None, client=None):
    """Register the shipment of this store for this online invoice.

    Returns the registered row. A failed attempt raises the error of
    Tipax. A lost answer leaves a pending row and raises the error.
    """
    _check_options(options)
    if invoice.status == STATUS_VOID:
        raise ValidationError(MSG_VOID)
    last = selectors.latest_shipment(invoice, store)
    if last is not None:
        if last.status == TipaxShipment.Status.REGISTERED:
            return last
        if last.status == TipaxShipment.Status.PENDING:
            raise TipaxShipmentConflictError(MSG_PENDING)
    origin, destination, parcel = _prepare(store, invoice, options)
    if client is None:
        client = _make_client()
    success_url, failure_url = _callback_urls()
    attempt = _next_attempt(invoice, store)
    code = rules.secondary_trace_code(invoice.pk, store.pk, attempt)
    order = rules.build_order(
        trace_code=code,
        origin=origin,
        destination=destination,
        parcel=parcel,
        options=options,
        success_url=success_url,
        failure_url=failure_url,
    )
    shipment = _create_pending(invoice, store, code, origin)
    return _send(client, shipment, order, actor)


def _check_options(options):
    missing = [key for key in REQUIRED_OPTIONS if key not in options]
    if missing:
        raise ValueError("missing options: " + ", ".join(missing))


def _required(text, message):
    text = (text or "").strip()
    if not text:
        raise ValidationError(message)
    return text


def _prepare(store, invoice, options):
    try:
        items, warehouse = selectors.collect_parcel(invoice, store)
        parcel = rules.package_data(items)
        latitude = rules.clean_latitude(options["origin_latitude"])
        longitude = rules.clean_longitude(options["origin_longitude"])
        sender = rules.pick_mobile(
            store.phone_number,
            store.seller.phone_number,
            label=LABEL_SENDER,
        )
        receiver = rules.pick_mobile(
            invoice.counterparty_phone, label=LABEL_RECEIVER
        )
    except rules.ShipmentRuleError as exc:
        raise ValidationError(exc.message) from None
    origin_address = _required(warehouse.address, MSG_NO_ORIGIN_ADDRESS)
    address = _required(
        invoice.delivery_address, MSG_NO_DESTINATION_ADDRESS
    )
    receiver_name = _required(
        invoice.counterparty_name, MSG_NO_RECEIVER_NAME
    )
    origin_city = resolve_tipax_city(warehouse.province, warehouse.city)
    destination_city = resolve_tipax_city(
        invoice.delivery_province, invoice.delivery_city
    )
    origin = {
        "name": store.name,
        "mobile": sender,
        "city_id": origin_city.tipax_id,
        "address": origin_address,
        "latitude": latitude,
        "longitude": longitude,
    }
    destination = {
        "name": receiver_name,
        "mobile": receiver,
        "city_id": destination_city.tipax_id,
        "address": address,
    }
    return origin, destination, parcel


def _make_client():
    row = TipaxSettings.objects.filter(pk=SETTINGS_ID).first()
    if row is None:
        raise TipaxNotConfiguredError()
    used = _snapshot(row)
    if not all(used):
        raise TipaxNotConfiguredError()
    return TipaxClient(*used)


def _callback_urls():
    try:
        return (
            rules.clean_callback_url(settings.TIPAX_SUCCESS_CALLBACK_URL),
            rules.clean_callback_url(settings.TIPAX_FAILURE_CALLBACK_URL),
        )
    except rules.ShipmentRuleError:
        raise TipaxNotConfiguredError() from None


def _next_attempt(invoice, store):
    old = TipaxShipment.objects.filter(invoice=invoice, store=store)
    return old.count() + 1


def _check_not_void(invoice):
    """Lock the invoice and read its status again.

    A cancel locks the same row, so the two cannot pass each other.
    """
    status = (
        Invoice.objects.select_for_update()
        .values_list("status", flat=True)
        .get(pk=invoice.pk)
    )
    if status == STATUS_VOID:
        raise ValidationError(MSG_VOID)


def _create_pending(invoice, store, code, origin):
    try:
        with transaction.atomic():
            _check_not_void(invoice)
            return TipaxShipment.objects.create(
                invoice=invoice,
                store=store,
                secondary_trace_code=code,
                origin_latitude=origin["latitude"],
                origin_longitude=origin["longitude"],
            )
    except IntegrityError:
        raise TipaxShipmentConflictError(MSG_BUSY) from None


def _send(client, shipment, order, actor):
    try:
        data = client.register_order(order)
        tracking, correlation = rules.read_register_answer(data)
    except TipaxError as error:
        if _is_definite(error):
            _mark_failed(shipment, error, actor)
        raise
    _mark_registered(shipment, tracking, correlation, actor)
    return shipment


def _is_definite(error):
    """True only when Tipax surely did not register the order."""
    if isinstance(error, TipaxAuthError):
        return True
    if not isinstance(error, TipaxRequestRejectedError):
        return False
    status = getattr(error, "upstream_status", None)
    if isinstance(status, bool) or not isinstance(status, int):
        return False
    return 400 <= status < 500 and status != 408


def _error_text(error):
    parts = [type(error).__name__]
    status = getattr(error, "upstream_status", None)
    if status is not None:
        parts.append(str(status))
    message = getattr(error, "upstream_message", None)
    if message:
        parts.append(str(message))
    return " | ".join(parts)


def _metadata(shipment, **extra):
    data = {
        "invoice_id": shipment.invoice_id,
        "secondary_trace_code": shipment.secondary_trace_code,
    }
    data.update(extra)
    return data


def _mark_registered(shipment, tracking, correlation, actor):
    with transaction.atomic():
        shipment.status = TipaxShipment.Status.REGISTERED
        shipment.tracking_code = tracking
        shipment.correlation_id = correlation
        shipment.save(
            update_fields=[
                "status",
                "tracking_code",
                "correlation_id",
                "updated_at",
            ]
        )
        log_event(
            action=SHIPMENT_REGISTERED,
            actor=actor,
            store=shipment.store,
            target=shipment,
            metadata=_metadata(shipment, tracking_code=tracking),
        )


def _mark_failed(shipment, error, actor):
    text = _error_text(error)
    with transaction.atomic():
        shipment.status = TipaxShipment.Status.FAILED
        shipment.error_message = text
        shipment.save(
            update_fields=["status", "error_message", "updated_at"]
        )
        log_event(
            action=SHIPMENT_FAILED,
            actor=actor,
            store=shipment.store,
            target=shipment,
            metadata=_metadata(shipment, error=text),
        )