"""Read-only transfer queries. Views must read transfers only through these."""
from django.db.models import Q

from apps.inventory.models import StockTransfer


def _transfers():
    return StockTransfer.objects.select_related(
        "from_warehouse", "to_warehouse", "owner"
    ).prefetch_related("lines__variant__product__unit")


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