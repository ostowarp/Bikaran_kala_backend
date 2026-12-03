from apps.inventory.models import Warehouse


def _list(store, is_active):
    # store=None means the platform's central warehouses.
    queryset = Warehouse.objects.filter(store=store)
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    return queryset


def list_store_warehouses(store, *, is_active=None):
    return _list(store, is_active)


def list_central_warehouses(*, is_active=None):
    return _list(None, is_active)


def get_store_warehouse(store, warehouse_id):
    """Only a warehouse of this store; any other id gives None."""
    return Warehouse.objects.filter(store=store, pk=warehouse_id).first()


def get_central_warehouse(warehouse_id):
    return Warehouse.objects.filter(store=None, pk=warehouse_id).first()