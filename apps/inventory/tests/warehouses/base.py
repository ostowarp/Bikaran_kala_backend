from apps.inventory.models import Warehouse

ADDRESS = {"province": "تهران", "city": "تهران", "address": "خیابان ولیعصر"}


def make_warehouse(store=None, name="Main", **extra):
    return Warehouse.objects.create(store=store, name=name, **{**ADDRESS, **extra})


def fill_warehouses(store, count):
    """Fast way to reach a limit. Names are W0, W1, ..."""
    Warehouse.objects.bulk_create(
        [Warehouse(store=store, name=f"W{i}", **ADDRESS) for i in range(count)]
    )