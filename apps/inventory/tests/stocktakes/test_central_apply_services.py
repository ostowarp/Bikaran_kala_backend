"""Applying a central stocktake never records place sources."""
from decimal import Decimal

from apps.inventory.models import StockItem
from apps.inventory.stock import services as stock_services
from apps.inventory.stocktakes import services

from .flow_base import StocktakeFlowBase


class CentralApplyTests(StocktakeFlowBase):
    def test_decrease_records_no_sources(self):
        self.platform_stock(self.central, "5")
        take = services.start_stocktake(
            actor=self.admin, warehouse=self.central, kind="full",
        )
        line = self.platform_line(take)
        self.count(take, (line, "3", "recount"))
        services.submit_stocktake(actor=self.admin, stocktake=take)
        services.apply_stocktake(actor=self.admin, stocktake=take)
        [move] = self.moves(take)
        item = StockItem.objects.get(warehouse=self.central)
        self.assertEqual(item.quantity, Decimal("3"))
        self.assertEqual(move.kind, stock_services.KIND_COUNT_OUT)
        self.assertEqual(move.placement_sources, {})