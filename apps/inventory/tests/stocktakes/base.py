from decimal import Decimal

from apps.access.factories import make_user
from apps.inventory.models import Stocktake, StocktakeLine


def make_stocktake(warehouse, kind="partial", created_by=None, **extra):
    return Stocktake.objects.create(
        warehouse=warehouse,
        kind=kind,
        created_by=created_by or make_user(),
        **extra,
    )


def make_line(
    stocktake, variant, owner=None, expected="5", counted=None, **extra
):
    if counted is not None:
        counted = Decimal(str(counted))
    return StocktakeLine.objects.create(
        stocktake=stocktake,
        variant=variant,
        owner=owner,
        expected_quantity=Decimal(str(expected)),
        counted_quantity=counted,
        **extra,
    )