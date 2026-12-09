from apps.inventory.models import WarehouseLocation


def make_location(warehouse, code="A-1", **extra):
    return WarehouseLocation.objects.create(
        warehouse=warehouse, code=code, **extra
    )