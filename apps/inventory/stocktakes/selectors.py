"""Read-only stocktake queries. Views must read stocktakes only through these."""
from django.db.models import Count, F, Q

from apps.inventory.models import Stocktake, StocktakeLine

OPEN_STATUSES = ("counting", "submitted")


def _stocktakes():
    return Stocktake.objects.select_related("warehouse")


def _filter(qs, status, kind, warehouse_id):
    if status is not None:
        qs = qs.filter(status=status)
    if kind is not None:
        qs = qs.filter(kind=kind)
    if warehouse_id is not None:
        qs = qs.filter(warehouse_id=warehouse_id)
    return qs.order_by("-id")


def list_store_stocktakes(store, *, status=None, kind=None, warehouse_id=None):
    """Counts of the store's own warehouses."""
    return _filter(
        _stocktakes().filter(warehouse__store=store), status, kind, warehouse_id
    )


def list_all_stocktakes(*, store=None, platform=False, status=None, kind=None,
                        warehouse_id=None):
    """Platform view. store=<Store> or platform=True (central warehouses) narrows."""
    if store is not None and platform:
        raise ValueError("Use either store or platform, not both.")
    qs = _stocktakes()
    if store is not None:
        qs = qs.filter(warehouse__store=store)
    elif platform:
        qs = qs.filter(warehouse__store__isnull=True)
    return _filter(qs, status, kind, warehouse_id)


def get_store_stocktake(store, stocktake_id):
    # An outsider's id is "not found": same answer as a missing id.
    return _stocktakes().filter(warehouse__store=store, pk=stocktake_id).first()


def get_stocktake(stocktake_id):
    return _stocktakes().filter(pk=stocktake_id).first()


def get_open_stocktake(warehouse):
    return _stocktakes().filter(
        warehouse=warehouse, status__in=OPEN_STATUSES
    ).first()


def list_stocktake_lines(stocktake, *, only_uncounted=False,
                         only_discrepancy=False):
    """Lines are not loaded with the stocktake: a full count can have thousands."""
    qs = StocktakeLine.objects.filter(stocktake=stocktake).select_related(
        "variant__product__unit", "owner"
    )
    if only_uncounted:
        qs = qs.filter(counted_quantity__isnull=True)
    if only_discrepancy:
        qs = qs.filter(counted_quantity__isnull=False).exclude(
            counted_quantity=F("expected_quantity")
        )
    return qs.order_by("id")


def get_stocktake_counts(stocktake):
    """Line totals of one stocktake in one query, without loading the lines."""
    counted = Q(counted_quantity__isnull=False)
    differs = Q(counted_quantity__gt=F("expected_quantity")) | Q(
        counted_quantity__lt=F("expected_quantity")
    )
    return StocktakeLine.objects.filter(stocktake=stocktake).aggregate(
        line_count=Count("id"),
        counted_count=Count("id", filter=counted),
        discrepancy_count=Count("id", filter=differs),
    )