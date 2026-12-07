from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from apps.core.audit import log_event
from apps.inventory.models import Warehouse, WarehouseLocation

from . import rules

CREATED = "warehouse_location.created"
RENAMED = "warehouse_location.renamed"
ACTIVATED = "warehouse_location.activated"
DEACTIVATED = "warehouse_location.deactivated"

_UNIQUE_KEY = "warehouse_location_unique_key"
_NAME_LIMIT = WarehouseLocation._meta.get_field("name").max_length


def _clean_name(value):
    if not isinstance(value, str):
        raise ValidationError({"name": ["نام محل باید متن باشد."]})
    value = value.strip()
    if len(value) > _NAME_LIMIT:
        raise ValidationError({"name": ["نام محل بیش از حد طولانی است."]})
    return value


def _lock_warehouse(pk):
    warehouse = Warehouse.objects.select_for_update().get(pk=pk)
    if warehouse.store_id is None:
        raise ValidationError(
            {"warehouse": ["این عملیات مخصوص انبار فروشگاه است."]}
        )
    return warehouse


def _lock_location(location):
    warehouse = _lock_warehouse(location.warehouse_id)
    row = WarehouseLocation.objects.select_for_update().get(
        pk=location.pk, warehouse=warehouse
    )
    return warehouse, row


def _require_active(warehouse):
    if not warehouse.is_active:
        raise ValidationError({"warehouse": ["انبار غیرفعال است."]})


def _duplicate_code():
    return ValidationError({"code": ["این کد محل در این انبار وجود دارد."]})


def _assert_key_free(warehouse, key):
    taken = WarehouseLocation.objects.filter(warehouse=warehouse, code_key=key)
    if taken.exists():
        raise _duplicate_code()


def _log(action, actor, warehouse, location):
    log_event(
        action=action,
        actor=actor,
        store=warehouse.store,
        target=location,
        metadata={"warehouse_id": warehouse.pk},
    )


def create_location(*, actor, warehouse, code, name=""):
    try:
        key = rules.make_code_key(code)
    except rules.LocationRuleError as exc:
        raise ValidationError({"code": [str(exc)]}) from exc

    name = _clean_name(name)
    with transaction.atomic():
        warehouse = _lock_warehouse(warehouse.pk)
        _require_active(warehouse)
        _assert_key_free(warehouse, key)
        try:
            with transaction.atomic():
                row = WarehouseLocation.objects.create(
                    warehouse=warehouse, code=code, name=name
                )
        except IntegrityError as exc:
            diag = getattr(exc.__cause__, "diag", None)
            if getattr(diag, "constraint_name", None) != _UNIQUE_KEY:
                raise
            raise _duplicate_code() from exc
        _log(CREATED, actor, warehouse, row)
    return row


def rename_location(*, actor, location, name):
    name = _clean_name(name)
    with transaction.atomic():
        warehouse, row = _lock_location(location)
        if row.name == name:
            return row
        row.name = name
        row.save(update_fields=["name", "updated_at"])
        _log(RENAMED, actor, warehouse, row)
    return row


def set_location_active(*, actor, location, is_active):
    if not isinstance(is_active, bool):
        raise ValidationError({"is_active": ["وضعیت فعال بودن نامعتبر است."]})
    with transaction.atomic():
        warehouse, row = _lock_location(location)
        if row.is_active == is_active:
            return row
        if is_active:
            _require_active(warehouse)
        row.is_active = is_active
        row.save(update_fields=["is_active", "updated_at"])
        action = ACTIVATED if is_active else DEACTIVATED
        _log(action, actor, warehouse, row)
    return row