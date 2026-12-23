"""Stock services: the only place that writes stock items and movements."""
from decimal import Decimal

from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from apps.catalog.models import ProductVariant, StoreProduct
from apps.core.audit import log_event
from apps.inventory.models import StockItem, StockMovement
from apps.inventory.placements.selectors import placed_total
from apps.inventory.placements.services import take_stock
from apps.inventory.stock import rules

OPENING = "stock.opening"
ADJUSTED = "stock.adjusted"
PLATFORM_ADJUSTED = "stock.platform_adjusted"
TRANSFER_IN = "stock.transfer_in"
TRANSFER_OUT = "stock.transfer_out"
COUNT_IN = "stock.count_in"
COUNT_OUT = "stock.count_out"
PURCHASE_IN = "stock.purchase_in"
SALE_OUT = "stock.sale_out"
SALE_RETURN = "stock.sale_return"

KIND_OPENING = "opening"
KIND_ADJUSTMENT = "adjustment"
KIND_PLATFORM_ADJUSTMENT = "platform_adjustment"
KIND_TRANSFER_IN = "transfer_in"
KIND_TRANSFER_OUT = "transfer_out"
KIND_COUNT_IN = "count_in"
KIND_COUNT_OUT = "count_out"
KIND_PURCHASE_IN = "purchase_in"
KIND_SALE_OUT = "sale_out"
KIND_SALE_RETURN = "sale_return"

APPROVED = "approved"

LOG_ACTIONS = {
    KIND_OPENING: OPENING,
    KIND_ADJUSTMENT: ADJUSTED,
    KIND_PLATFORM_ADJUSTMENT: PLATFORM_ADJUSTED,
    KIND_TRANSFER_IN: TRANSFER_IN,
    KIND_TRANSFER_OUT: TRANSFER_OUT,
    KIND_COUNT_IN: COUNT_IN,
    KIND_COUNT_OUT: COUNT_OUT,
    KIND_PURCHASE_IN: PURCHASE_IN,
    KIND_SALE_OUT: SALE_OUT,
    KIND_SALE_RETURN: SALE_RETURN,
}


def _fail(field, message):
    raise ValidationError({field: [message]})


def _run(field, func, *args, **kwargs):
    """Call a pure rule and turn StockRuleError into a DRF error."""
    try:
        return func(*args, **kwargs)
    except rules.StockRuleError as exc:
        _fail(field, str(exc))


def _check_can_receive(warehouse, variant, owner):
    """Increases need an active warehouse/variant and a sellable product."""
    if not warehouse.is_active:
        _fail("warehouse_id", "انبار غیرفعال است.")
    product = variant.product
    if not variant.is_active or not product.is_active:
        _fail("variant_id", "کالا یا واریانت غیرفعال است.")
    if warehouse.store_id is None and product.status != APPROVED:
        _fail("variant_id", "کالا هنوز تأیید نشده و در انبار مرکزی پذیرفته نمی‌شود.")
    if owner is not None and not StoreProduct.objects.filter(
        store=owner, variant=variant
    ).exists():
        _fail("variant_id", "این کالا در فهرست کالاهای فروشگاه نیست.")


def _find_item(warehouse, variant, owner):
    return (
        StockItem.objects.select_for_update()
        .filter(warehouse=warehouse, variant=variant, owner=owner)
        .first()
    )


def _create_item(warehouse, variant, owner):
    """Create an empty row; on a race, lock and return the winner's row."""
    try:
        with transaction.atomic():
            return StockItem.objects.create(
                warehouse=warehouse, variant=variant, owner=owner,
                quantity=Decimal("0"),
            )
    except IntegrityError:
        return _find_item(warehouse, variant, owner)


def apply_movement(
    *, actor, warehouse, variant, owner, kind, change, reason="",
    min_reason=0, first_kind=None, reference_type="", reference_id="",
    from_locations=False, location=None,
):
    """Apply one signed change to a stock row, write the movement and the log.

    Returns the created StockMovement.
    With from_locations, a decrease is also taken out of the placements:
    from `location` if given, else the unplaced units first, then the
    smallest places. The movement keeps where it came from.
    """
    if kind not in LOG_ACTIONS:
        raise ValueError(f"Unsupported movement kind: {kind}")
    with transaction.atomic():
        variant = ProductVariant.objects.select_related("product__unit").get(
            pk=variant.pk
        )
        unit = variant.product.unit
        allows_decimal = bool(unit and unit.allows_decimal)
        delta = _run("change", rules.clean_change, change,
                     allows_decimal=allows_decimal)
        wrong_in = delta <= 0 and kind in (
            KIND_TRANSFER_IN, KIND_COUNT_IN, KIND_PURCHASE_IN,
            KIND_SALE_RETURN,
        )
        wrong_out = delta >= 0 and kind in (
            KIND_TRANSFER_OUT, KIND_COUNT_OUT, KIND_SALE_OUT,
        )
        if wrong_in or wrong_out:
            raise ValueError(f"Wrong sign for movement kind: {kind}")
        if location is not None and not (from_locations and delta < 0):
            raise ValueError(
                "A location needs from_locations and a decrease."
            )
        text = _run("reason", rules.clean_reason, reason, min_length=min_reason)
        _run("warehouse_id", rules.validate_owner_for_warehouse, owner, warehouse)
        # A returned order goes back even if the goods are off.
        if delta > 0 and kind != KIND_SALE_RETURN:
            _check_can_receive(warehouse, variant, owner)

        item = _find_item(warehouse, variant, owner)
        used_kind = kind
        if item is None:
            if delta < 0:
                _fail("change", "موجودی کافی نیست.")
            item = _create_item(warehouse, variant, owner)
            if first_kind:
                used_kind = first_kind

        new_quantity = item.quantity + delta
        if new_quantity < 0:
            _fail("change", "موجودی کافی نیست.")
        if new_quantity > rules.MAX_QUANTITY:
            _fail("change", "موجودی از سقف مجاز بیشتر می‌شود.")
        sources = {}
        if delta < 0 and from_locations:
            sources = take_stock(item, -delta, location)
        elif delta < 0 and new_quantity < placed_total(item):
            _fail(
                "change",
                "بخشی از موجودی در محل‌ها چیده شده است. "
                "اول از محل‌ها بردارید.",
            )

        item.quantity = new_quantity
        item.save(update_fields=["quantity", "updated_at"])
        movement = StockMovement.objects.create(
            stock_item=item, kind=used_kind, change=delta,
            quantity_after=new_quantity, reason=text, actor=actor,
            reference_type=reference_type, reference_id=reference_id,
            placement_sources=sources,
        )
        log_event(
            action=LOG_ACTIONS[used_kind],
            actor=actor,
            store=owner,
            target=item,
            metadata={
                "stock_item_id": item.pk,
                "warehouse_id": warehouse.pk,
                "variant_id": variant.pk,
                "owner_store_id": owner.pk if owner else None,
                "change": str(delta),
                "quantity_after": str(new_quantity),
                **({"placement_sources": sources} if sources else {}),
            },
        )
        return movement


def adjust_stock(*, actor, store, warehouse, variant, change, reason=""):
    """Seller adjusts own row in own warehouse; first time is an opening."""
    if warehouse.store_id != store.pk:
        _fail("warehouse_id", "این انبار متعلق به فروشگاه شما نیست.")
    return apply_movement(
        actor=actor, warehouse=warehouse, variant=variant, owner=store,
        kind=KIND_ADJUSTMENT, change=change, reason=reason,
        first_kind=KIND_OPENING,
    )


def platform_adjust_stock(*, actor, owner, warehouse, variant, change, reason):
    """Platform admin adjusts any row (owner may be None); reason is required."""
    return apply_movement(
        actor=actor, warehouse=warehouse, variant=variant, owner=owner,
        kind=KIND_PLATFORM_ADJUSTMENT, change=change, reason=reason,
        min_reason=rules.MIN_PLATFORM_REASON_LENGTH,
    )


check_can_receive = _check_can_receive