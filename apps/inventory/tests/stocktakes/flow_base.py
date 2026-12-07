from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.inventory.models import StockMovement, Stocktake
from apps.inventory.stocktakes import services
from apps.inventory.tests.stock.api_base import SellerStockTestBase
from apps.inventory.tests.stock.base import (
    make_stock_item, make_stock_variant, make_store_product,
)
from apps.inventory.tests.warehouses.base import make_warehouse


class StocktakeFlowBase(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.admin = make_user()
        self.central = make_warehouse(name="Central")

    def stock(self, warehouse, quantity, variant=None):
        return make_stock_item(
            warehouse, variant or self.variant,
            owner=self.store, quantity=quantity,
        )

    def platform_stock(self, warehouse, quantity, variant=None):
        return make_stock_item(
            warehouse, variant or self.variant, owner=None, quantity=quantity,
        )

    def extra_variant(self):
        variant = make_stock_variant()
        make_store_product(self.store, variant, self.owner)
        return variant

    def start(self, kind="full", warehouse=None, lines=None, **extra):
        return services.start_stocktake(
            actor=self.owner, warehouse=warehouse or self.wh,
            kind=kind, lines=lines, **extra,
        )

    def line(self, stocktake, variant=None):
        return stocktake.lines.get(variant=variant or self.variant, owner=self.store)

    def platform_line(self, stocktake, variant=None):
        return stocktake.lines.get(
            variant=variant or self.variant, owner__isnull=True
        )

    def count(self, stocktake, *entries):
        """entries: (line, quantity) or (line, quantity, note)."""
        counts = []
        for entry in entries:
            item = {"line_id": entry[0].pk, "counted_quantity": entry[1]}
            if len(entry) > 2:
                item["note"] = entry[2]
            counts.append(item)
        return services.record_counts(
            actor=self.owner, stocktake=stocktake, counts=counts,
        )

    def reload(self, stocktake):
        return Stocktake.objects.get(pk=stocktake.pk)

    def moves(self, stocktake):
        return list(
            StockMovement.objects.filter(
                reference_type=services.REFERENCE_TYPE,
                reference_id=str(stocktake.pk),
            ).order_by("id")
        )

    def assert_error(self, field, func, *args, **kwargs):
        with self.assertRaises(ValidationError) as caught:
            func(*args, **kwargs)
        self.assertIn(field, caught.exception.detail)
        return caught.exception.detail[field]