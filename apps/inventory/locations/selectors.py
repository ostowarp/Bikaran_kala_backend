from django.db.models import Q

from apps.inventory.models import WarehouseLocation


def _in_warehouse(warehouse):
    if warehouse.store_id is None:
        return WarehouseLocation.objects.none()
    return WarehouseLocation.objects.filter(warehouse=warehouse)


def list_locations(warehouse, *, prefix=None, is_active=None):
    """prefix, when supplied, is the result of rules.clean_prefix()."""
    rows = _in_warehouse(warehouse)
    if is_active is not None:
        rows = rows.filter(is_active=is_active)
    if prefix is not None:
        rows = rows.filter(
            Q(code_key=prefix[:-1]) | Q(code_key__startswith=prefix)
        )
    return rows


def get_location(warehouse, location_id):
    return _in_warehouse(warehouse).filter(pk=location_id).first()