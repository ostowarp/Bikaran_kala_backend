"""Read-only stock queries. Views must read stock only through these."""
from decimal import Decimal

from django.db.models import (
    DecimalField,
    Exists,
    F,
    OuterRef,
    Subquery,
    Sum,
    Value,
)
from django.db.models.functions import Coalesce

from apps.access.models import StoreMembership
from apps.inventory.models import StockItem, StockMovement, StockPlacement

ZERO = Decimal("0")


def _items():
    return StockItem.objects.select_related(
        "warehouse", "variant__product__unit", "owner"
    )


def _filter_items(qs, warehouse_id, variant_id, include_zero):
    if warehouse_id is not None:
        qs = qs.filter(warehouse_id=warehouse_id)
    if variant_id is not None:
        qs = qs.filter(variant_id=variant_id)
    if not include_zero:
        qs = qs.filter(quantity__gt=0)
    return qs


def _placed():
    """Units of a stock row that lie in locations, as a subquery."""
    total = (
        StockPlacement.objects.filter(stock_item=OuterRef("pk"))
        .order_by()
        .values("stock_item")
        .annotate(total=Sum("quantity"))
        .values("total")
    )
    return Coalesce(
        Subquery(total),
        Value(ZERO),
        output_field=DecimalField(max_digits=15, decimal_places=3),
    )


def list_store_stock(store, *, warehouse_id=None, variant_id=None,
                     include_zero=False, location_key=None):
    """Rows owned by the store, in its own and in central warehouses.

    Every row has `placed` and `unplaced`. With `location_key`, only
    rows that have units in that location are kept.
    """
    rows = _filter_items(_items().filter(owner=store),
                         warehouse_id, variant_id, include_zero)
    if location_key is not None:
        there = StockPlacement.objects.filter(
            stock_item=OuterRef("pk"), location__code_key=location_key
        )
        rows = rows.filter(Exists(there))
    return rows.annotate(placed=_placed()).annotate(
        unplaced=F("quantity") - F("placed")
    )


def list_platform_stock(*, warehouse_id=None, variant_id=None,
                        include_zero=False):
    """Rows owned by the platform itself (no seller)."""
    return _filter_items(_items().filter(owner__isnull=True),
                         warehouse_id, variant_id, include_zero)


def list_all_stock(*, store=None, platform=False, warehouse_id=None,
                   variant_id=None, include_zero=False):
    if store is not None and platform:
        raise ValueError("store and platform cannot be used together")
    qs = _items()
    if store is not None:
        qs = qs.filter(owner=store)
    elif platform:
        qs = qs.filter(owner__isnull=True)
    return _filter_items(qs, warehouse_id, variant_id, include_zero)


def get_stock_item(warehouse, variant, owner):
    return StockItem.objects.filter(
        warehouse=warehouse, variant=variant, owner=owner
    ).first()


def _movements():
    return StockMovement.objects.select_related(
        "stock_item__warehouse", "stock_item__variant__product", "stock_item__owner"
    )


def _filter_movements(qs, warehouse_id, variant_id, kind):
    if warehouse_id is not None:
        qs = qs.filter(stock_item__warehouse_id=warehouse_id)
    if variant_id is not None:
        qs = qs.filter(stock_item__variant_id=variant_id)
    if kind:
        qs = qs.filter(kind=kind)
    return qs


def list_store_movements(store, *, warehouse_id=None, variant_id=None, kind=None):
    return _filter_movements(_movements().filter(stock_item__owner=store),
                             warehouse_id, variant_id, kind)


def list_all_movements(*, store=None, platform=False, warehouse_id=None,
                       variant_id=None, kind=None):
    if store is not None and platform:
        raise ValueError("store and platform cannot be used together")
    qs = _movements()
    if store is not None:
        qs = qs.filter(stock_item__owner=store)
    elif platform:
        qs = qs.filter(stock_item__owner__isnull=True)
    return _filter_movements(qs, warehouse_id, variant_id, kind)


def availability_for_variants(store, variant_ids):
    """Return {variant_id: {"pos_available", "online_available"}} as Decimals.

    pos: the store's rows in its own active warehouses.
    online: pos plus the store's rows in active central warehouses.
    """
    ids = list(variant_ids)
    result = {
        vid: {"pos_available": ZERO, "online_available": ZERO} for vid in ids
    }
    rows = (
        StockItem.objects.filter(
            owner=store, variant_id__in=ids, quantity__gt=0,
            warehouse__is_active=True,
        )
        .values("variant_id", "warehouse__store_id")
        .annotate(total=Sum("quantity"))
    )
    for row in rows:
        entry = result[row["variant_id"]]
        if row["warehouse__store_id"] == store.pk:
            entry["pos_available"] += row["total"]
        entry["online_available"] += row["total"]
    return result


def platform_available(variant_ids):
    """Return {variant_id: quantity} of platform-owned stock in active warehouses."""
    ids = list(variant_ids)
    result = {vid: ZERO for vid in ids}
    rows = (
        StockItem.objects.filter(
            owner__isnull=True, variant_id__in=ids, quantity__gt=0,
            warehouse__is_active=True,
        )
        .values("variant_id")
        .annotate(total=Sum("quantity"))
    )
    for row in rows:
        result[row["variant_id"]] = row["total"]
    return result


def get_store_member_user_ids(store):
    """Ids of the store owner and of its active members, as a set."""
    ids = set(
        StoreMembership.objects.filter(store=store, is_active=True)
        .values_list("user_id", flat=True)
    )
    ids.add(store.seller.owner_id)
    return ids