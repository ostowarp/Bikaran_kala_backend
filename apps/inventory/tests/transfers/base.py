from decimal import Decimal

from apps.inventory.models import StockTransfer, StockTransferLine

KIND = StockTransfer.Kind
STATUS = StockTransfer.Status


def make_transfer(from_warehouse, to_warehouse, requested_by, owner,
                  kind=KIND.SELLER_TO_PLATFORM, **extra):
    return StockTransfer.objects.create(
        kind=kind, from_warehouse=from_warehouse, to_warehouse=to_warehouse,
        requested_by=requested_by, owner=owner, **extra,
    )


def make_transfer_line(transfer, variant, quantity_requested="50", **extra):
    return StockTransferLine.objects.create(
        transfer=transfer, variant=variant,
        quantity_requested=Decimal(str(quantity_requested)), **extra,
    )