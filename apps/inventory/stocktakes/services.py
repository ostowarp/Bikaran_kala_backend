"""Stocktake services: the only place that writes stocktakes and their lines."""
from decimal import Decimal

from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core.audit import log_event
from apps.inventory.models import (
    StockItem, StockMovement, Stocktake, StocktakeLine, Warehouse,
)
from apps.inventory.stock import rules as stock_rules
from apps.inventory.stock import services as stock_services
from apps.inventory.stocktakes import rules

REFERENCE_TYPE = "inventory.stocktake"

STARTED = "stocktake.started"
COUNTED = "stocktake.counted"
SUBMITTED = "stocktake.submitted"
REJECTED = "stocktake.rejected"
CANCELLED = "stocktake.cancelled"
APPLIED = "stocktake.applied"

STATUS = Stocktake.Status
KIND = Stocktake.Kind
OPEN_STATUSES = (STATUS.COUNTING, STATUS.SUBMITTED)
ZERO = Decimal("0")
MAX_LISTED_IDS = 10


def _fail(field, message):
    raise ValidationError({field: [message]})


def _run(field, func, *args, **kwargs):
    """Call a pure rule and turn StocktakeRuleError into a DRF error."""
    try:
        return func(*args, **kwargs)
    except rules.StocktakeRuleError as exc:
        _fail(field, str(exc))


def _ids_text(ids):
    shown = "، ".join(str(pk) for pk in ids[:MAX_LISTED_IDS])
    extra = len(ids) - MAX_LISTED_IDS
    return shown + (f" و {extra} مورد دیگر" if extra > 0 else "")


def _allows_decimal(variant):
    unit = variant.product.unit
    return bool(unit and unit.allows_decimal)


def _check_owner(owner, warehouse):
    try:
        stock_rules.validate_owner_for_warehouse(owner, warehouse)
    except stock_rules.StockRuleError as exc:
        _fail("lines", str(exc))


def _prepare_partial(warehouse, lines):
    """lines: [{"variant": ProductVariant, "owner": Store or None}].

    Returns [(variant_id, owner_id)].
    """
    lines = list(lines or [])
    _run("lines", rules.validate_line_count, KIND.PARTIAL, len(lines))
    keys = [
        (line["variant"].pk, line["owner"].pk if line["owner"] else None)
        for line in lines
    ]
    _run("lines", rules.validate_unique_lines, keys)
    for line in lines:
        _check_owner(line["owner"], warehouse)
    return keys


def _last_movement_ids(warehouse, variant_ids=None):
    """{stock_item_id: id of its last ledger movement} in one query."""
    qs = StockMovement.objects.filter(stock_item__warehouse_id=warehouse.pk)
    if variant_ids is not None:
        qs = qs.filter(stock_item__variant_id__in=variant_ids)
    rows = qs.order_by().values("stock_item_id").annotate(last=Max("id"))
    return {row["stock_item_id"]: row["last"] for row in rows}


def _lock_stocktake(stocktake):
    return (
        Stocktake.objects.select_for_update(of=("self",))
        .select_related("warehouse__store")
        .get(pk=stocktake.pk)
    )


def _begin(stocktake, target):
    """Lock the stocktake and check the status path."""
    locked = _lock_stocktake(stocktake)
    _run("status", rules.validate_transition, locked.status, target)
    return locked


def _finish(stocktake, target, actor, by_field, at_field, **fields):
    stocktake.status = target
    setattr(stocktake, by_field, actor)
    setattr(stocktake, at_field, timezone.now())
    for name, value in fields.items():
        setattr(stocktake, name, value)
    stocktake.save(
        update_fields=["status", by_field, at_field, "updated_at", *fields]
    )


def _log(action, actor, stocktake, **extra):
    log_event(
        action=action,
        actor=actor,
        store=stocktake.warehouse.store,
        target=stocktake,
        metadata={
            "stocktake_id": stocktake.pk,
            "kind": stocktake.kind,
            "warehouse_id": stocktake.warehouse_id,
            **extra,
        },
    )


def start_stocktake(*, actor, warehouse, kind, lines=None, note=""):
    """Open a count and take a snapshot of the system stock.

    full    -> every stock row of the warehouse (zero rows too); lines must be empty.
    partial -> only the given [{"variant", "owner"}] lines.
    """
    if kind not in rules.KINDS:
        raise ValueError(f"Unsupported stocktake kind: {kind}")
    text = _run("note", rules.clean_note, note)
    keys = None
    variant_ids = None
    if kind == KIND.PARTIAL:
        keys = _prepare_partial(warehouse, lines)
        variant_ids = sorted({variant_id for variant_id, _owner_id in keys})
    elif lines:
        _fail("lines", "در انبارگردانی کامل ردیف‌ها خودکار ساخته می‌شوند.")
    with transaction.atomic():
        locked = Warehouse.objects.select_for_update(no_key=True).get(
            pk=warehouse.pk
        )
        if Stocktake.objects.filter(
            warehouse=locked, status__in=OPEN_STATUSES
        ).exists():
            _fail("warehouse_id", "برای این انبار انبارگردانی باز وجود دارد.")
        items = StockItem.objects.select_for_update().filter(warehouse=locked)
        if variant_ids is not None:
            items = items.filter(variant_id__in=variant_ids)
        items = list(items.order_by("variant_id", "id"))
        if kind == KIND.FULL:
            wanted = [(item.variant_id, item.owner_id, item) for item in items]
        else:
            by_key = {(item.variant_id, item.owner_id): item for item in items}
            wanted = [
                (variant_id, owner_id, by_key.get((variant_id, owner_id)))
                for variant_id, owner_id in keys
            ]
        _run("lines", rules.validate_line_count, kind, len(wanted))
        last = _last_movement_ids(locked, variant_ids)
        stocktake = Stocktake.objects.create(
            warehouse=locked, kind=kind, note=text, created_by=actor,
        )
        StocktakeLine.objects.bulk_create([
            StocktakeLine(
                stocktake=stocktake, variant_id=variant_id, owner_id=owner_id,
                expected_quantity=item.quantity if item else ZERO,
                expected_last_movement_id=last.get(item.pk) if item else None,
            )
            for variant_id, owner_id, item in wanted
        ])
        _log(STARTED, actor, stocktake, line_count=len(wanted))
        return stocktake


def record_counts(*, actor, stocktake, counts):
    """Write counted quantities. Only while counting; a line can be re-counted.

    counts: [{"line_id": int, "counted_quantity": value, "note": text (optional)}].
    A missing "note" key keeps the old note.
    """
    counts = list(counts or [])
    if not counts:
        _fail("lines", "دست‌کم یک ردیف شمارش لازم است.")
    ids = [item["line_id"] for item in counts]
    if len(set(ids)) != len(ids):
        _fail("lines", "ردیف تکراری در یک درخواست مجاز نیست.")
    with transaction.atomic():
        locked = _lock_stocktake(stocktake)
        _run("status", rules.validate_editable, locked.status)
        lines = (
            StocktakeLine.objects.filter(stocktake=locked, pk__in=ids)
            .select_related("variant__product__unit")
            .in_bulk()
        )
        unknown = [pk for pk in ids if pk not in lines]
        if unknown:
            _fail("lines", f"ردیف‌های {_ids_text(unknown)} در این انبارگردانی نیست.")
        for item in counts:
            line = lines[item["line_id"]]
            line.counted_quantity = _run(
                "lines", rules.clean_counted_quantity, item["counted_quantity"],
                allows_decimal=_allows_decimal(line.variant),
            )
            if "note" in item:
                line.note = _run(
                    "lines", rules.clean_line_note, item["note"],
                    has_discrepancy=False,
                )
        StocktakeLine.objects.bulk_update(
            list(lines.values()), ["counted_quantity", "note"]
        )
        locked.save(update_fields=["updated_at"])
        _log(COUNTED, actor, locked, line_count=len(lines))
        return list(lines.values())


def submit_stocktake(*, actor, stocktake):
    """Send the count for approval: every line counted, every difference explained."""
    with transaction.atomic():
        locked = _begin(stocktake, STATUS.SUBMITTED)
        rows = list(locked.lines.values_list(
            "pk", "expected_quantity", "counted_quantity", "note"
        ))
        uncounted = sum(1 for _pk, _exp, counted, _note in rows if counted is None)
        _run("lines", rules.validate_ready_to_submit, uncounted)
        missing = []
        for pk, expected, counted, note in rows:
            differs = rules.has_discrepancy(expected, counted)
            try:
                rules.clean_line_note(note, has_discrepancy=differs)
            except rules.StocktakeRuleError:
                missing.append(pk)
        if missing:
            _fail(
                "lines",
                f"ردیف‌های {_ids_text(missing)} اختلاف دارند و یادداشت ندارند.",
            )
        _finish(locked, STATUS.SUBMITTED, actor, "submitted_by", "submitted_at")
        _log(SUBMITTED, actor, locked)
        return locked


def reject_stocktake(*, actor, stocktake, reason):
    text = _run("reason", rules.clean_rejection_reason, reason)
    with transaction.atomic():
        locked = _begin(stocktake, STATUS.REJECTED)
        _finish(locked, STATUS.REJECTED, actor, "rejected_by", "rejected_at",
                rejection_reason=text)
        _log(REJECTED, actor, locked)
        return locked


def cancel_stocktake(*, actor, stocktake):
    with transaction.atomic():
        locked = _begin(stocktake, STATUS.CANCELLED)
        _finish(locked, STATUS.CANCELLED, actor, "cancelled_by", "cancelled_at")
        _log(CANCELLED, actor, locked)
        return locked


def apply_stocktake(*, actor, stocktake):
    """Write the differences into the ledger, all or nothing.

    A line that differs makes one count_in or count_out movement. A line that
    matches makes none. If the stock moved after the snapshot, nothing is applied.
    In a seller warehouse a decrease also comes out of the places.
    """
    with transaction.atomic():
        locked = _begin(stocktake, STATUS.APPLIED)
        warehouse = locked.warehouse
        lines = list(
            locked.lines.select_related("variant__product__unit", "owner")
            .order_by("variant_id", "id")
        )
        variant_ids = None
        items = StockItem.objects.select_for_update().filter(warehouse=warehouse)
        if locked.kind == KIND.PARTIAL:
            variant_ids = sorted({line.variant_id for line in lines})
            items = items.filter(variant_id__in=variant_ids)
        by_key = {
            (item.variant_id, item.owner_id): item
            for item in items.order_by("variant_id", "id")
        }
        last = _last_movement_ids(warehouse, variant_ids)
        stale = []
        for line in lines:
            item = by_key.get((line.variant_id, line.owner_id))
            if rules.is_stale(
                expected_quantity=line.expected_quantity,
                expected_last_movement_id=line.expected_last_movement_id,
                current_quantity=item.quantity if item else ZERO,
                current_last_movement_id=last.get(item.pk) if item else None,
            ):
                stale.append(line.pk)
        if stale:
            _fail(
                "lines",
                f"موجودی ردیف‌های {_ids_text(stale)} پس از شروع تغییر کرده است. "
                "انبارگردانی را لغو و برای همین کالاها دوباره شروع کنید.",
            )
        changed = []
        from_places = warehouse.store_id is not None
        for line in lines:
            if line.counted_quantity is None:
                raise ValueError("A submitted stocktake has an uncounted line.")
            delta = line.counted_quantity - line.expected_quantity
            if delta == 0:
                continue
            kind = (
                stock_services.KIND_COUNT_IN if delta > 0
                else stock_services.KIND_COUNT_OUT
            )
            stock_services.apply_movement(
                actor=actor, warehouse=warehouse, variant=line.variant,
                owner=line.owner, kind=kind, change=delta, reason=line.note,
                reference_type=REFERENCE_TYPE, reference_id=str(locked.pk),
                from_locations=from_places,
            )
            changed.append({
                "line_id": line.pk,
                "variant_id": line.variant_id,
                "owner_store_id": line.owner_id,
                "expected": str(line.expected_quantity),
                "counted": str(line.counted_quantity),
            })
        _finish(locked, STATUS.APPLIED, actor, "applied_by", "applied_at")
        _log(APPLIED, actor, locked, line_count=len(lines),
             movement_count=len(changed), changes=changed)
        return locked