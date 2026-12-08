from decimal import Decimal

from django.db.models import Sum

from apps.inventory.models import StockItem, StockPlacement


def placed_total(stock_item):
    """Units of a stock row that lie in locations (the rest has none)."""
    total = StockPlacement.objects.filter(stock_item=stock_item).aggregate(
        total=Sum("quantity")
    )["total"]
    return total or Decimal("0")


def get_store_stock_item(store, stock_item_id):
    """A stock row owned by this store, or None."""
    return (
        StockItem.objects.filter(owner=store, pk=stock_item_id)
        .select_related("warehouse")
        .first()
    )


def placement_summary(stock_item):
    """Numbers and rows shown for one stock row."""
    rows = list(
        StockPlacement.objects.filter(stock_item=stock_item)
        .select_related("location")
    )
    placed = sum((row.quantity for row in rows), Decimal("0"))
    return {
        "stock_item_id": stock_item.pk,
        "quantity": stock_item.quantity,
        "placed": placed,
        "unplaced": stock_item.quantity - placed,
        "placements": rows,
    }