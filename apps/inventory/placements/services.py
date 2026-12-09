"""Placement services: the only place that writes StockPlacement rows."""
from decimal import Decimal
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.catalog.models import ProductVariant
from apps.core.audit import log_event
from apps.inventory.locations import rules as location_rules
from apps.inventory.locations.services import create_location
from apps.inventory.models import (
    StockItem,
    StockPlacement,
    Warehouse,
    WarehouseLocation,
)
from apps.inventory.placements.selectors import placed_total
from apps.inventory.stock import rules

PLACED = "stock_placement.placed"
MOVED = "stock_placement.moved"
REMOVED = "stock_placement.removed"


def _fail(field, message):
    raise ValidationError({field: [message]})


def _clean_quantity(stock_item, value):
    """Return a positive quantity with 3 decimals, or raise."""
    variant = ProductVariant.objects.select_related("product__unit").get(
        pk=stock_item.variant_id
    )
    unit = variant.product.unit
    allows_decimal = bool(unit and unit.allows_decimal)
    try:
        amount = rules.clean_change(value, allows_decimal=allows_decimal)
    except rules.StockRuleError as exc:
        _fail("quantity", str(exc))
    if amount < 0:
        _fail("quantity", "تعداد باید بزرگ‌تر از صفر باشد.")
    return amount


def _lock_item(store, stock_item):
    """Lock the stock row first; every writer uses this same order."""
    item = StockItem.objects.select_for_update().get(pk=stock_item.pk)
    warehouse = Warehouse.objects.get(pk=item.warehouse_id)
    if warehouse.store_id != store.pk:
        _fail("stock_item", "این موجودی متعلق به انبار فروشگاه شما نیست.")
    return item, warehouse


def _lock_locations(item, **named):
    """Lock the named locations in pk order; each must be in the warehouse."""
    pks = sorted({location.pk for location in named.values()})
    query = (
        WarehouseLocation.objects.select_for_update()
        .filter(pk__in=pks)
        .order_by("pk")
    )
    found = {row.pk: row for row in query}
    rows = {}
    for name, location in named.items():
        row = found.get(location.pk)
        if row is None or row.warehouse_id != item.warehouse_id:
            _fail(name, "محل انتخاب‌شده در انبار این موجودی نیست.")
        rows[name] = row
    return rows


def _require_receiving(warehouse, name, row):
    if not warehouse.is_active:
        _fail(name, "انبار غیرفعال است.")
    if not row.is_active:
        _fail(name, "محل غیرفعال است.")


def _add(item, location, amount):
    row = (
        StockPlacement.objects.select_for_update()
        .filter(stock_item=item, location=location)
        .first()
    )
    if row is None:
        StockPlacement.objects.create(
            stock_item=item, location=location, quantity=amount
        )
        return
    row.quantity += amount
    row.save(update_fields=["quantity", "updated_at"])


def _take(item, location, amount, field="quantity"):
    row = (
        StockPlacement.objects.select_for_update()
        .filter(stock_item=item, location=location)
        .first()
    )
    if row is None or row.quantity < amount:
        _fail(field, "در این محل به این تعداد موجودی نیست.")
    if row.quantity == amount:
        row.delete()
        return
    row.quantity -= amount
    row.save(update_fields=["quantity", "updated_at"])


def _log(action, actor, store, item, quantity, **ids):
    log_event(
        action=action,
        actor=actor,
        store=store,
        target=item,
        metadata={
            "stock_item_id": item.pk,
            "warehouse_id": item.warehouse_id,
            "quantity": str(quantity),
            **ids,
        },
    )


def place_stock(*, actor, store, stock_item, location, quantity):
    """Put quantity units of a stock row into a location."""
    amount = _clean_quantity(stock_item, quantity)
    with transaction.atomic():
        item, warehouse = _lock_item(store, stock_item)
        rows = _lock_locations(item, location=location)
        _require_receiving(warehouse, "location", rows["location"])
        if placed_total(item) + amount > item.quantity:
            _fail(
                "quantity", "جمع تعداد در محل‌ها از موجودی بیشتر می‌شود."
            )
        _add(item, rows["location"], amount)
        _log(PLACED, actor, store, item, amount, location_id=location.pk)


def move_stock(*, actor, store, stock_item, source, target, quantity):
    """Move quantity units between two locations of one warehouse."""
    amount = _clean_quantity(stock_item, quantity)
    if source.pk == target.pk:
        _fail("target", "مبدأ و مقصد یکسان است.")
    with transaction.atomic():
        item, warehouse = _lock_item(store, stock_item)
        rows = _lock_locations(item, source=source, target=target)
        _require_receiving(warehouse, "target", rows["target"])
        _take(item, rows["source"], amount)
        _add(item, rows["target"], amount)
        _log(
            MOVED, actor, store, item, amount,
            source_location_id=source.pk, target_location_id=target.pk,
        )


def remove_stock(*, actor, store, stock_item, location, quantity):
    """Take quantity units out of a location; zero deletes the row."""
    amount = _clean_quantity(stock_item, quantity)
    with transaction.atomic():
        item, _warehouse = _lock_item(store, stock_item)
        rows = _lock_locations(item, location=location)
        _take(item, rows["location"], amount)
        _log(REMOVED, actor, store, item, amount, location_id=location.pk)


def _by_code_errors(exc):
    """Show a location error under the field the client sent."""
    detail = exc.detail
    if not isinstance(detail, dict) or "location" not in detail:
        return exc
    return ValidationError(
        {
            ("location_code" if key == "location" else key): value
            for key, value in detail.items()
        }
    )


def place_stock_by_code(
    *, actor, store, stock_item, code, quantity, create=False,
    can_create=False,
):
    """Place units by location code, optionally creating the location.

    It is one transaction: a failed placement leaves no new empty
    location behind.
    """
    _clean_quantity(stock_item, quantity)
    try:
        code = location_rules.clean_code(code)
        key = location_rules.make_code_key(code)
    except location_rules.LocationRuleError as exc:
        _fail("location_code", str(exc))

    with transaction.atomic():
        warehouse = Warehouse.objects.get(pk=stock_item.warehouse_id)
        if warehouse.store_id != store.pk:
            _fail(
                "stock_item",
                "این موجودی متعلق به انبار فروشگاه شما نیست.",
            )

        location = WarehouseLocation.objects.filter(
            warehouse=warehouse, code_key=key
        ).first()
        if location is None:
            if not create:
                _fail("location_code", "محل پیدا نشد.")
            if not can_create:
                _fail(
                    "create_if_missing", "برای ساخت محل مجوز لازم است."
                )

            warehouse = Warehouse.objects.select_for_update().get(
                pk=warehouse.pk
            )
            location = WarehouseLocation.objects.filter(
                warehouse=warehouse, code_key=key
            ).first()
            if location is None:
                location = create_location(
                    actor=actor,
                    warehouse=warehouse,
                    code=code,
                )

        try:
            place_stock(
                actor=actor,
                store=store,
                stock_item=stock_item,
                location=location,
                quantity=quantity,
            )
        except ValidationError as exc:
            raise _by_code_errors(exc) from exc


def _fmt(value):
    return f"{value:.3f}"


def _source(location, amount):
    return {
        "location_id": location.pk,
        "code": location.code,
        "quantity": _fmt(amount),
    }


def take_stock(item, amount, location=None):
    """Take `amount` out of the placements of a locked stock row.

    With a location, all of it comes from there. Without one, the unplaced
    units go first, then the places with the fewest units (the smaller code
    first on a tie). Returns where it came from, for the ledger row.
    """
    if location is not None:
        _take(item, location, amount, field="location")
        return {
            "unplaced": _fmt(Decimal("0")),
            "locations": [_source(location, amount)],
        }
    free = item.quantity - placed_total(item)
    from_free = min(amount, free)
    rest = amount - from_free
    taken = []
    if rest > 0:
        rows = list(
            StockPlacement.objects.select_for_update(of=("self",))
            .select_related("location")
            .filter(stock_item=item)
            .order_by("quantity", "location__code", "location_id")
        )
        for row in rows:
            part = min(row.quantity, rest)
            _take(item, row.location, part)
            taken.append(_source(row.location, part))
            rest -= part
            if rest == 0:
                break
    return {"unplaced": _fmt(from_free), "locations": taken}