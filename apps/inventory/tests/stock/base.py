from decimal import Decimal

from apps.access.factories import make_user
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct
from apps.inventory.models import StockItem, StockMovement


def make_stock_variant(**product_extra):
    """An approved product with one default variant."""
    product = make_product(status=CatalogProduct.Status.APPROVED, **product_extra)
    return make_variant(product, is_default=True)


def make_stock_item(warehouse, variant, owner=None, quantity=0):
    return StockItem.objects.create(
        warehouse=warehouse, variant=variant, owner=owner, quantity=quantity
    )


def make_movement(
    stock_item,
    change="5",
    kind=StockMovement.Kind.ADJUSTMENT,
    actor=None,
    **extra,
):
    extra.setdefault("quantity_after", Decimal("10"))
    return StockMovement.objects.create(
        stock_item=stock_item,
        kind=kind,
        change=Decimal(str(change)),
        actor=actor or make_user(),
        **extra,
    )