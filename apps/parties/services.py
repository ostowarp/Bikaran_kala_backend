"""Write operations of the parties: create, update, activate."""

from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from apps.core.audit import log_event

from . import rules, selectors
from .models import Party

CREATED = "party.created"
UPDATED = "party.updated"
KIND_CHANGED = "party.kind_changed"
ACTIVATED = "party.activated"
DEACTIVATED = "party.deactivated"

_ROLE_FIELD_NAMES = ("is_customer", "is_supplier")
_ROLE_LABELS = {
    selectors.ROLE_CUSTOMER: "مشتری",
    selectors.ROLE_SUPPLIER: "تأمین‌کننده",
}
_DUPLICATE_MESSAGES = {
    "national_id": "این شماره ملی قبلاً در این فروشگاه ثبت شده است.",
    "legal_national_id": (
        "این شناسه ملی حقوقی قبلاً در این فروشگاه ثبت شده است."
    ),
}
_CONSTRAINT_FIELDS = {
    "party_store_national_id_uniq": "national_id",
    "party_store_legal_national_id_uniq": "legal_national_id",
}


def _error(field, message):
    return ValidationError({field: [message]})


def _clean_kind(value):
    try:
        return rules.clean_kind(value)
    except rules.PartyRuleError as exc:
        raise _error("kind", str(exc)) from exc


def _clean_values(kind, values):
    try:
        return rules.clean_values(kind, values)
    except rules.PartyFieldErrors as exc:
        raise ValidationError(exc.errors) from exc


def _clean_roles(is_customer, is_supplier, fallback):
    try:
        return rules.clean_roles(is_customer, is_supplier)
    except rules.PartyRuleError as exc:
        if not isinstance(is_customer, bool):
            field = "is_customer"
        elif not isinstance(is_supplier, bool):
            field = "is_supplier"
        else:
            field = fallback
        raise _error(field, str(exc)) from exc


def _create_roles(role, data):
    """Roles of a new row. The role of the path must stay on."""
    own = selectors.ROLE_FIELDS[role]
    is_customer, is_supplier = _clean_roles(
        data.pop("is_customer", role == selectors.ROLE_CUSTOMER),
        data.pop("is_supplier", role == selectors.ROLE_SUPPLIER),
        own,
    )
    roles = {"is_customer": is_customer, "is_supplier": is_supplier}
    if not roles[own]:
        label = _ROLE_LABELS[role]
        raise _error(
            own, f"برای ثبت در این بخش، نقش {label} باید فعال باشد."
        )
    return roles


def _update_roles(row, data):
    sent = [name for name in _ROLE_FIELD_NAMES if name in data]
    is_customer, is_supplier = _clean_roles(
        data.pop("is_customer", row.is_customer),
        data.pop("is_supplier", row.is_supplier),
        sent[0] if sent else "is_customer",
    )
    return {"is_customer": is_customer, "is_supplier": is_supplier}


def _assert_unique(store_id, values, exclude_pk=None):
    errors = {}
    for field, message in _DUPLICATE_MESSAGES.items():
        if not values.get(field):
            continue
        taken = Party.objects.filter(
            store_id=store_id, **{field: values[field]}
        )
        if exclude_pk is not None:
            taken = taken.exclude(pk=exclude_pk)
        if taken.exists():
            errors[field] = [message]
    if errors:
        raise ValidationError(errors)


def _duplicate_error(exc):
    """A friendly error for our unique constraints, else None."""
    diag = getattr(exc.__cause__, "diag", None)
    name = getattr(diag, "constraint_name", None)
    field = _CONSTRAINT_FIELDS.get(name)
    if field is None:
        return None
    return _error(field, _DUPLICATE_MESSAGES[field])


def _lock(party):
    return Party.objects.select_for_update().get(
        pk=party.pk, store_id=party.store_id
    )


def _log(action, actor, party, metadata=None):
    # Metadata never holds values (phone, national id, ...), only names.
    log_event(
        action=action,
        actor=actor,
        store=party.store,
        target=party,
        metadata=metadata,
    )


def create_party(*, actor, store, role, data):
    data = dict(data)
    kind = _clean_kind(data.pop("kind", None))
    roles = _create_roles(role, data)
    values = _clean_values(kind, data)
    if "name" not in values:
        raise _error("name", "نام را وارد کنید.")
    with transaction.atomic():
        _assert_unique(store.pk, values)
        try:
            with transaction.atomic():
                row = Party.objects.create(
                    store=store, kind=kind, **roles, **values
                )
        except IntegrityError as exc:
            error = _duplicate_error(exc)
            if error is None:
                raise
            raise error from exc
        _log(CREATED, actor, row, {"kind": kind})
    return row


def _save_changes(row, changes):
    for field, value in changes.items():
        setattr(row, field, value)
    try:
        with transaction.atomic():
            row.save(update_fields=[*changes, "updated_at"])
    except IntegrityError as exc:
        error = _duplicate_error(exc)
        if error is None:
            raise
        raise error from exc


def _log_update(actor, row, old_kind, changes, cleared):
    cleared_fields = [f for f in cleared if f in changes]
    fields = [f for f in changes if f not in cleared_fields]
    _log(UPDATED, actor, row, {"fields": fields})
    if "kind" in changes:
        _log(
            KIND_CHANGED,
            actor,
            row,
            {
                "old_kind": old_kind,
                "new_kind": row.kind,
                "cleared_fields": cleared_fields,
            },
        )


def update_party(*, actor, party, data):
    data = dict(data)
    with transaction.atomic():
        row = _lock(party)
        old_kind = row.kind
        kind = _clean_kind(data.pop("kind", old_kind))
        roles = _update_roles(row, data)
        values = _clean_values(kind, data)
        cleared = rules.fields_to_clear(old_kind, kind)
        wanted = {"kind": kind, **roles, **values}
        for field in cleared:
            wanted[field] = rules.EMPTY_VALUES[field]
        changes = {
            field: value
            for field, value in wanted.items()
            if getattr(row, field) != value
        }
        if not changes:
            return row
        _assert_unique(row.store_id, changes, exclude_pk=row.pk)
        _save_changes(row, changes)
        _log_update(actor, row, old_kind, changes, cleared)
    return row


def set_party_active(*, actor, party, is_active):
    if not isinstance(is_active, bool):
        raise _error("is_active", "وضعیت فعال بودن نامعتبر است.")
    with transaction.atomic():
        row = _lock(party)
        if row.is_active == is_active:
            return row
        row.is_active = is_active
        row.save(update_fields=["is_active", "updated_at"])
        _log(ACTIVATED if is_active else DEACTIVATED, actor, row)
    return row