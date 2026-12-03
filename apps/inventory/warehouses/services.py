"""Create, edit, activate and choose the default warehouse.

The owner of a warehouse is a store (seller warehouse) or None (platform
central warehouse). Only ids and field names go to the audit log, never
names or addresses.
"""

from django.db import connection, transaction
from rest_framework.exceptions import ValidationError

from apps.catalog.common.text import normalize_persian_text
from apps.core.audit import log_event
from apps.inventory.models import Warehouse
from apps.stores.profile.address_rules import clean_place_name, clean_postal_code

from .rules import (
    MAX_NAME_LENGTH,
    clean_warehouse_name,
    max_warehouses_for,
    missing_address_fields,
)

CREATED = "warehouse.created"
UPDATED = "warehouse.updated"
ACTIVATED = "warehouse.activated"
DEACTIVATED = "warehouse.deactivated"
DEFAULT_CHANGED = "warehouse.default_changed"

# First number of the advisory lock; the second is the store id (0 = central).
LOCK_NAMESPACE = 7300

EDITABLE_FIELDS = ("name", "province", "city", "address", "postal_code")
_ADDRESS_FIELDS = ("province", "city", "address")
_MAX_LENGTHS = {"name": MAX_NAME_LENGTH, "province": 100, "city": 100}
_LABELS = {"name": "نام انبار", "province": "استان", "city": "شهر", "address": "آدرس"}
_CLEANERS = {
    "name": lambda value: clean_warehouse_name(normalize_persian_text(value)),
    "province": clean_place_name,
    "city": clean_place_name,
    "address": normalize_persian_text,
}


def _required(field):
    return [f"{_LABELS[field]} الزامی است."]


def _clean_values(values, current=None):
    """Clean the given fields and return {field: cleaned}.

    Raises one 400 error with every problem. current holds the existing
    address values (for edits), so a field that is not sent still counts
    as filled.
    """
    current = current or {}
    cleaned, errors = {}, {}
    for field, value in values.items():
        if field == "postal_code":
            try:
                cleaned[field] = clean_postal_code(value)
            except ValidationError as exc:
                errors[field] = exc.detail
            continue
        text = _CLEANERS[field](value)
        cleaned[field] = text
        limit = _MAX_LENGTHS.get(field)
        if limit and len(text) > limit:
            errors[field] = [f"{_LABELS[field]} حداکثر {limit} حرف می‌تواند باشد."]
    if "name" in cleaned and not cleaned["name"]:
        errors["name"] = _required("name")
    state = {f: cleaned.get(f, current.get(f, "")) for f in _ADDRESS_FIELDS}
    for field in missing_address_fields(**state):
        errors[field] = _required(field)
    if errors:
        raise ValidationError(errors)
    return cleaned


def _lock_owner(store_id):
    """One change at a time per owner (a store, or the central warehouses)."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s, %s)", [LOCK_NAMESPACE, store_id or 0]
        )


def _lock_warehouse(warehouse):
    _lock_owner(warehouse.store_id)
    return Warehouse.objects.select_for_update().get(pk=warehouse.pk)


def _assert_name_free(store_id, name, exclude_pk=None):
    taken = Warehouse.objects.filter(store_id=store_id, name=name)
    if exclude_pk is not None:
        taken = taken.exclude(pk=exclude_pk)
    if taken.exists():
        raise ValidationError({"name": ["انبار دیگری با این نام وجود دارد."]})


def create_warehouse(
    *, actor, store, name, province, city, address, postal_code=""
):
    """store=None creates a central warehouse. The first one of an owner becomes default."""
    values = _clean_values(
        {
            "name": name,
            "province": province,
            "city": city,
            "address": address,
            "postal_code": postal_code,
        }
    )
    store_id = store.pk if store is not None else None
    with transaction.atomic():
        _lock_owner(store_id)
        count = Warehouse.objects.filter(store_id=store_id).count()
        limit = max_warehouses_for(store)
        if count >= limit:
            raise ValidationError(
                {"non_field_errors": [f"حداکثر {limit} انبار مجاز است."]}
            )
        _assert_name_free(store_id, values["name"])
        warehouse = Warehouse.objects.create(
            store=store, is_default=(count == 0), **values
        )
        log_event(
            action=CREATED,
            actor=actor,
            store=store,
            target=warehouse,
            metadata={"warehouse_id": warehouse.pk, "is_default": warehouse.is_default},
        )
    return warehouse


def update_warehouse(*, actor, warehouse, changes):
    """Change only the given fields (name and address). Nothing changed: no save, no log."""
    unknown = set(changes) - set(EDITABLE_FIELDS)
    if unknown:
        raise ValueError(f"Fields cannot be edited here: {sorted(unknown)}")
    with transaction.atomic():
        locked = _lock_warehouse(warehouse)
        current = {f: getattr(locked, f) for f in _ADDRESS_FIELDS}
        cleaned = _clean_values(changes, current=current)
        changed = [f for f, value in cleaned.items() if getattr(locked, f) != value]
        if not changed:
            return locked
        if "name" in changed:
            _assert_name_free(locked.store_id, cleaned["name"], exclude_pk=locked.pk)
        for field in changed:
            setattr(locked, field, cleaned[field])
        locked.save(update_fields=[*changed, "updated_at"])
        log_event(
            action=UPDATED,
            actor=actor,
            store=locked.store,
            target=locked,
            metadata={"warehouse_id": locked.pk, "fields": changed},
        )
    return locked


def _set_active(*, actor, warehouse, is_active):
    with transaction.atomic():
        locked = _lock_warehouse(warehouse)
        if locked.is_active == is_active:
            return locked
        if not is_active and locked.is_default:
            raise ValidationError(
                {
                    "warehouse": [
                        "انبار پیش‌فرض را نمی‌توان غیرفعال کرد. اول انبار دیگری را پیش‌فرض کنید."
                    ]
                }
            )
        locked.is_active = is_active
        locked.save(update_fields=["is_active", "updated_at"])
        log_event(
            action=ACTIVATED if is_active else DEACTIVATED,
            actor=actor,
            store=locked.store,
            target=locked,
            metadata={"warehouse_id": locked.pk},
        )
    return locked


def activate_warehouse(*, actor, warehouse):
    return _set_active(actor=actor, warehouse=warehouse, is_active=True)


def deactivate_warehouse(*, actor, warehouse):
    return _set_active(actor=actor, warehouse=warehouse, is_active=False)


def set_default_warehouse(*, actor, warehouse):
    """Make this warehouse the default of its owner. It must be active."""
    with transaction.atomic():
        locked = _lock_warehouse(warehouse)
        if locked.is_default:
            return locked
        if not locked.is_active:
            raise ValidationError(
                {"warehouse": ["انبار غیرفعال را نمی‌توان پیش‌فرض کرد."]}
            )
        # Remove the old default first: the database allows only one.
        Warehouse.objects.filter(store_id=locked.store_id, is_default=True).update(
            is_default=False
        )
        locked.is_default = True
        locked.save(update_fields=["is_default", "updated_at"])
        log_event(
            action=DEFAULT_CHANGED,
            actor=actor,
            store=locked.store,
            target=locked,
            metadata={"warehouse_id": locked.pk},
        )
    return locked