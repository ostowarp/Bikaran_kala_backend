from decimal import Decimal

from django.db.models import Sum

from apps.inventory.models import StockPlacement


def placed_total(stock_item):
    """Units of a stock row that lie in locations (the rest has none)."""
    total = StockPlacement.objects.filter(stock_item=stock_item).aggregate(
        total=Sum("quantity")
    )["total"]
    return total or Decimal("0")