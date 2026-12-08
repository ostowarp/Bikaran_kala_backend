"""Transfer services: the only place that writes transfers and their lines."""
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.catalog.models import ProductVariant
from apps.core.audit import log_event
from apps.inventory.models import (
    StockItem, StockTransfer, StockTransferLine, Warehouse,
)
from apps.inventory.locations import selectors as location_selectors
from apps.inventory.stock import services as stock_services
from apps.inventory.transfers import rules

REFERENCE_TYPE = "inventory.stocktransfer"

REQUESTED = "transfer.requested"
APPROVED = "transfer.approved"
REJECTED = "transfer.rejected"
CANCELLED = "transfer.cancelled"
SHIPPED = "transfer.shipped"
RECEIVED = "transfer.received"
COMPLETED = "transfer.completed"

STATUS = StockTransfer.Status

STAMPS = {
    "approve": ("approved_by", "approved_at"),
    "reject": ("rejected_by", "rejected_at"),
    "cancel": ("cancelled_by", "cancelled_at"),
    "ship": ("shipped_by", "shipped_at"),
    "receive": ("received_by", "received_at"),
}


def _fail(field, message):
    raise ValidationError({field: [message]})


def _run(field, func, *args, **kwargs):
    """Call a pure rule and turn TransferRuleError into a DRF error."""
    try:
        return func(*args, **kwargs)
    except rules.TransferRuleError as exc:
        _fail(field, str(exc))


def _allows_decimal(variant):
    unit = variant.product.unit
    return bool(unit and unit.allows_decimal)


def _fresh(warehouse):
    return Warehouse.objects.get(pk=warehouse.pk)


def _validate_header(kind, from_warehouse, to_warehouse, owner, note):
    _run("warehouse_id", rules.validate_warehouses_for_kind,
         kind, from_warehouse, to_warehouse, owner)
    return _run("note", rules.clean_text, note, label="یادداشت")


def _prepare_lines(lines):
    """lines: [{"variant": ProductVariant, "quantity": value}].

    Returns [(variant, quantity)] sorted by variant id.
    """
    lines = list(lines or [])
    _run("lines", rules.validate_line_count, len(lines))
    ids = [line["variant"].pk for line in lines]
    _run("lines", rules.validate_unique_variants, ids)
    variants = ProductVariant.objects.select_related("product__unit").in_bulk(ids)
    prepared = []
    for line in lines:
        variant = variants[line["variant"].pk]
        quantity = _run(
            "lines", rules.clean_quantity, line["quantity"],
            allows_decimal=_allows_decimal(variant),
        )
        prepared.append((variant, quantity))
    prepared.sort(key=lambda pair: pair[0].pk)
    return prepared


def _lock_rows(owner, warehouses, variant_ids):
    """Lock existing stock rows in a fixed order, so two transfers cannot deadlock."""
    list(
        StockItem.objects.select_for_update()
        .filter(
            owner=owner,
            warehouse_id__in=[w.pk for w in warehouses],
            variant_id__in=list(variant_ids),
        )
        .order_by("warehouse_id", "variant_id")
    )


def _locked_lines(transfer):
    return list(
        transfer.lines.select_related("variant__product__unit")
        .order_by("variant_id")
    )


def _move(actor, transfer, warehouse, variant, change, kind,
          from_locations=False, location=None):
    return stock_services.apply_movement(
        actor=actor, warehouse=warehouse, variant=variant,
        owner=transfer.owner, kind=kind, change=change,
        reference_type=REFERENCE_TYPE, reference_id=str(transfer.pk),
        from_locations=from_locations, location=location,
    )


def _pick_locations(warehouse, locations, variant_ids):
    """locations: {variant_id: location_id}. Returns {variant_id: location}.

    The variant must be one of the transfer lines and the location must be
    in the source warehouse. A central warehouse has no locations.
    """
    if not locations:
        return {}
    if warehouse.store_id is None:
        _fail("lines", "در انبار مرکزی محل انتخاب نمی‌شود.")
    picked = {}
    for variant_id, location_id in locations.items():
        if variant_id not in variant_ids:
            _fail(
                "lines", f"کالای {variant_id} جزو ردیف‌های انتقال نیست."
            )
        location = location_selectors.get_location(warehouse, location_id)
        if location is None:
            _fail(
                "lines",
                f"ردیف کالای {variant_id}: محل در انبار مبدأ نیست.",
            )
        picked[variant_id] = location
    return picked


def _move_out(actor, transfer, warehouse, variant, quantity, location):
    """Take one line out of the source warehouse.

    In a seller warehouse it also comes out of the places. A short place
    is reported under lines, with the variant id.
    """
    try:
        return _move(
            actor, transfer, warehouse, variant, -quantity,
            stock_services.KIND_TRANSFER_OUT,
            from_locations=warehouse.store_id is not None,
            location=location,
        )
    except ValidationError as exc:
        if "location" not in exc.detail:
            raise
        message = exc.detail["location"][0]
        _fail("lines", f"ردیف کالای {variant.pk}: {message}")


def _meta_lines(lines, *fields):
    return [
        {"variant_id": line.variant_id,
         **{name: str(getattr(line, name)) for name in fields}}
        for line in lines
    ]


def _log(action, actor, transfer, **extra):
    log_event(
        action=action,
        actor=actor,
        store=transfer.owner,
        target=transfer,
        metadata={
            "transfer_id": transfer.pk,
            "kind": transfer.kind,
            "from_warehouse_id": transfer.from_warehouse_id,
            "to_warehouse_id": transfer.to_warehouse_id,
            "owner_store_id": transfer.owner_id,
            **extra,
        },
    )


def _begin(transfer, action, side):
    """Lock the transfer and check the side and the status path."""
    locked = (
        StockTransfer.objects.select_for_update(of=("self",))
        .select_related("from_warehouse", "to_warehouse")
        .get(pk=transfer.pk)
    )
    if rules.is_instant_kind(locked.kind):
        _fail("status", "انتقال فوری مرحله ندارد.")
    _run("status", rules.validate_actor_side, locked.kind, action, side)
    _run("status", rules.validate_transition,
         locked.status, rules.target_status(action))
    return locked


def _finish(transfer, action, actor, **fields):
    by_field, at_field = STAMPS[action]
    transfer.status = rules.target_status(action)
    setattr(transfer, by_field, actor)
    setattr(transfer, at_field, timezone.now())
    for name, value in fields.items():
        setattr(transfer, name, value)
    transfer.save(
        update_fields=["status", by_field, at_field, "updated_at", *fields]
    )


def create_instant_transfer(
    *, actor, kind, from_warehouse, to_warehouse, owner, lines, note="",
    locations=None,
):
    """Move goods now: out of the source and into the target in one transaction."""
    if not rules.is_instant_kind(kind):
        raise ValueError(f"Not an instant transfer kind: {kind}")
    text = _validate_header(kind, from_warehouse, to_warehouse, owner, note)
    prepared = _prepare_lines(lines)
    picked = _pick_locations(
        from_warehouse, locations, {variant.pk for variant, _q in prepared},
    )
    with transaction.atomic():
        source = _fresh(from_warehouse)
        target = _fresh(to_warehouse)
        now = timezone.now()
        transfer = StockTransfer.objects.create(
            kind=kind, status=STATUS.RECEIVED,
            from_warehouse=source, to_warehouse=target, owner=owner,
            note=text, requested_by=actor,
            shipped_by=actor, shipped_at=now,
            received_by=actor, received_at=now,
        )
        created = [
            StockTransferLine.objects.create(
                transfer=transfer, variant=variant, quantity_requested=quantity,
                quantity_sent=quantity, quantity_received=quantity,
            )
            for variant, quantity in prepared
        ]
        _lock_rows(owner, [source, target], [line.variant_id for line in created])
        for line in created:
            _move_out(actor, transfer, source, line.variant,
                      line.quantity_requested, picked.get(line.variant_id))
            _move(actor, transfer, target, line.variant,
                  line.quantity_requested, stock_services.KIND_TRANSFER_IN)
        _log(COMPLETED, actor, transfer,
             lines=_meta_lines(created, "quantity_requested"))
        return transfer


def request_transfer(
    *, actor, kind, from_warehouse, to_warehouse, owner, lines, note="",
):
    """Ask for a workflow transfer. No stock is reserved or moved yet."""
    if kind not in rules.WORKFLOW_KINDS:
        raise ValueError(f"Not a workflow transfer kind: {kind}")
    text = _validate_header(kind, from_warehouse, to_warehouse, owner, note)
    prepared = _prepare_lines(lines)
    with transaction.atomic():
        target = _fresh(to_warehouse)
        for variant, _quantity in prepared:
            stock_services.check_can_receive(target, variant, owner)
        transfer = StockTransfer.objects.create(
            kind=kind, from_warehouse=from_warehouse, to_warehouse=target,
            owner=owner, note=text, requested_by=actor,
        )
        created = [
            StockTransferLine.objects.create(
                transfer=transfer, variant=variant, quantity_requested=quantity,
            )
            for variant, quantity in prepared
        ]
        _log(REQUESTED, actor, transfer,
             lines=_meta_lines(created, "quantity_requested"))
        return transfer


def approve_transfer(*, actor, transfer):
    with transaction.atomic():
        locked = _begin(transfer, "approve", rules.PLATFORM)
        _finish(locked, "approve", actor)
        _log(APPROVED, actor, locked)
        return locked


def reject_transfer(*, actor, transfer, reason):
    with transaction.atomic():
        locked = _begin(transfer, "reject", rules.PLATFORM)
        text = _run("reason", rules.clean_text, reason, label="دلیل رد",
                    min_length=rules.MIN_REASON_LENGTH)
        _finish(locked, "reject", actor, rejection_reason=text)
        _log(REJECTED, actor, locked, reason=text)
        return locked


def cancel_transfer(*, actor, transfer):
    with transaction.atomic():
        locked = _begin(transfer, "cancel", rules.SELLER)
        _finish(locked, "cancel", actor)
        _log(CANCELLED, actor, locked)
        return locked


def ship_transfer(*, actor, transfer, side, locations=None):
    """Take the requested quantities out of the source warehouse.

    locations: {variant_id: location_id}, where to take a line from.
    """
    with transaction.atomic():
        locked = _begin(transfer, "ship", side)
        lines = _locked_lines(locked)
        picked = _pick_locations(
            locked.from_warehouse, locations,
            {line.variant_id for line in lines},
        )
        _lock_rows(locked.owner, [locked.from_warehouse],
                   [line.variant_id for line in lines])
        for line in lines:
            _move_out(actor, locked, locked.from_warehouse, line.variant,
                      line.quantity_requested, picked.get(line.variant_id))
            line.quantity_sent = line.quantity_requested
            line.save(update_fields=["quantity_sent"])
        _finish(locked, "ship", actor)
        _log(SHIPPED, actor, locked,
             lines=_meta_lines(lines, "quantity_sent"))
        return locked


def _received_amounts(lines, received):
    """received: {variant_id: quantity}, or None for "all that was sent"."""
    if received is None:
        return {line.pk: line.quantity_sent for line in lines}
    if set(received) != {line.variant_id for line in lines}:
        _fail("lines", "تعداد دریافتی باید برای همهٔ ردیف‌های انتقال داده شود.")
    amounts = {}
    for line in lines:
        quantity = _run(
            "lines", rules.clean_quantity, received[line.variant_id],
            allows_decimal=_allows_decimal(line.variant), allow_zero=True,
        )
        _run("lines", rules.validate_received_quantity,
             quantity, line.quantity_sent)
        amounts[line.pk] = quantity
    return amounts


def receive_transfer(*, actor, transfer, side, received=None,
                     discrepancy_note=""):
    """Put the received quantities into the target warehouse.

    A difference from the sent quantity is only recorded on the lines and in
    the note. The ledger stays exact: every movement is real.
    """
    with transaction.atomic():
        locked = _begin(transfer, "receive", side)
        if not locked.to_warehouse.is_active:
            _fail("warehouse_id", "انبار مقصد غیرفعال است.")
        lines = _locked_lines(locked)
        amounts = _received_amounts(lines, received)
        has_discrepancy = any(
            amounts[line.pk] != line.quantity_sent for line in lines
        )
        note = _run("discrepancy_note", rules.clean_discrepancy_note,
                    discrepancy_note, has_discrepancy=has_discrepancy)
        _lock_rows(locked.owner, [locked.to_warehouse],
                   [line.variant_id for line in lines])
        for line in lines:
            quantity = amounts[line.pk]
            if quantity > 0:
                _move(actor, locked, locked.to_warehouse, line.variant,
                      quantity, stock_services.KIND_TRANSFER_IN)
            line.quantity_received = quantity
            line.save(update_fields=["quantity_received"])
        _finish(locked, "receive", actor, discrepancy_note=note)
        _log(RECEIVED, actor, locked, has_discrepancy=has_discrepancy,
             lines=_meta_lines(lines, "quantity_sent", "quantity_received"))
        return locked