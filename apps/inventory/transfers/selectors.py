"""Read-only transfer queries. Views must read transfers only through these."""
from django.db.models import CharField, OuterRef, Prefetch, Q, Subquery
from django.db.models.functions import Cast

from apps.inventory.models import (
    StockMovement, StockTransfer, StockTransferLine,
)
from apps.inventory.stock.services import KIND_TRANSFER_OUT

# Same value as transfers.services.REFERENCE_TYPE (a test keeps them equal).
MOVEMENT_REFERENCE = "inventory.stocktransfer"


def _taken_sources():
    """Where the units of a line came from, read from its transfer_out."""
    movement = StockMovement.objects.filter(
        kind=KIND_TRANSFER_OUT,
        reference_type=MOVEMENT_REFERENCE,
        reference_id=Cast(OuterRef("transfer_id"), CharField()),
        stock_item__variant_id=OuterRef("variant_id"),
    ).order_by("-id")
    return Subquery(movement.values("placement_sources")[:1])


def _transfers():
    lines = StockTransferLine.objects.annotate(taken_sources=_taken_sources())
    return StockTransfer.objects.select_related(
        "from_warehouse", "to_warehouse", "owner"
    ).prefetch_related(
        Prefetch("lines", queryset=lines),
        "lines__variant__product__unit",
    )


def _filter(qs, status, kind, warehouse_id):
    if status is not None:
        qs = qs.filter(status=status)
    if kind is not None:
        qs = qs.filter(kind=kind)
    if warehouse_id is not None:
        qs = qs.filter(
            Q(from_warehouse_id=warehouse_id) | Q(to_warehouse_id=warehouse_id)
        )
    return qs


def list_store_transfers(store, *, status=None, kind=None, warehouse_id=None):
    """Transfers of the goods owned by this store."""
    return _filter(_transfers().filter(owner=store), status, kind, warehouse_id)


def list_all_transfers(*, store=None, platform=False, status=None, kind=None,
                       warehouse_id=None):
    """Platform view. store=<Store> or platform=True narrows by owner."""
    if store is not None and platform:
        raise ValueError("Use either store or platform, not both.")
    qs = _transfers()
    if store is not None:
        qs = qs.filter(owner=store)
    elif platform:
        qs = qs.filter(owner__isnull=True)
    return _filter(qs, status, kind, warehouse_id)


def get_store_transfer(store, transfer_id):
    """None when the transfer does not exist or belongs to another owner."""
    return _transfers().filter(owner=store, pk=transfer_id).first()


def get_transfer(transfer_id):
    return _transfers().filter(pk=transfer_id).first()