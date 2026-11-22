"""
سرویس نقش‌های فروشگاه: ساخت، ویرایش، حذف + نگهبان بالا کشیدن دسترسی.
"""
from django.db import IntegrityError, transaction
from django.db.models import Q
from apps.core.audit import log_event

from apps.access.checks import get_user_store_permission_codes, is_store_owner
from apps.access.exceptions import (
    InvalidRoleError,
    PrivilegeEscalationError,
    RoleImmutableError,
    RoleInUseError,
    RoleNameTakenError,
)
from apps.access.models import Permission, Role, StoreMembership
from apps.access.registry.catalog import STORE_CODES, expand_with_required
from apps.access.registry.types import STORE


def assert_can_grant(*, actor, store, codes):
    """
    جلوگیری از بالا کشیدن دسترسی:
    کسی نمی‌تواند مجوزی بدهد که خودش در این فروشگاه ندارد.
    actor=None یعنی خود سیستم. صاحب فروشگاه و ادمین کل معاف‌اند.
    """
    if actor is None:
        return
    if actor.is_superuser or is_store_owner(actor, store):
        return
    missing = set(codes) - get_user_store_permission_codes(actor, store)
    if missing:
        raise PrivilegeEscalationError()


def _clean_name(name):
    name = (name or "").strip()
    max_length = Role._meta.get_field("name").max_length
    if not name or len(name) > max_length:
        raise InvalidRoleError("نام نقش معتبر نیست.")
    return name


def _clean_codes(codes):
    codes = set(codes or [])
    if not codes:
        raise InvalidRoleError("حداقل یک مجوز باید انتخاب شود.")
    if not codes <= STORE_CODES:
        raise InvalidRoleError("یکی از مجوزهای انتخاب‌شده معتبر نیست.")
    return codes


def _load_permissions(codes):
    permissions = list(Permission.objects.filter(code__in=codes))
    if len(permissions) != len(codes):
        raise InvalidRoleError("مجوزها در دیتابیس همگام نیستند.")
    return permissions


def _ensure_name_free(store, name, exclude_pk=None):
    """نام نباید با نقش آماده یا نقش‌های دیگر همین فروشگاه یکی باشد."""
    clash = Role.objects.filter(scope=STORE, name=name).filter(
        Q(store=store) | Q(store__isnull=True)
    )
    if exclude_pk is not None:
        clash = clash.exclude(pk=exclude_pk)
    if clash.exists():
        raise RoleNameTakenError()


def _ensure_editable(role):
    if role.is_system or role.store_id is None or role.scope != STORE:
        raise RoleImmutableError()


def _lock_role(role):
    return (
        Role.objects.select_for_update(of=("self",))
        .select_related("store__seller")
        .get(pk=role.pk)
    )


@transaction.atomic
def create_store_role(*, store, name, permission_codes, actor=None):
    name = _clean_name(name)
    wanted = expand_with_required(_clean_codes(permission_codes))

    assert_can_grant(actor=actor, store=store, codes=wanted)
    _ensure_name_free(store, name)

    try:
        with transaction.atomic():
            role = Role.objects.create(
                scope=STORE, store=store, name=name, is_system=False
            )
    except IntegrityError:
        raise RoleNameTakenError()

    role.permissions.set(_load_permissions(wanted))

    log_event(
        action="role.created",
        actor=actor,
        store=store,
        target=role,
        metadata={"name": name, "permission_codes": sorted(wanted)},
    )

    return role

@transaction.atomic
def update_store_role(*, role, name=None, permission_codes=None, actor=None):
    role = _lock_role(role)
    _ensure_editable(role)

    changes = {}

    if name is not None:
        name = _clean_name(name)
        if name != role.name:
            _ensure_name_free(role.store, name, exclude_pk=role.pk)
            changes["name"] = {"old": role.name, "new": name}
            role.name = name
            try:
                with transaction.atomic():
                    role.save(update_fields=["name"])
            except IntegrityError:
                raise RoleNameTakenError()

    if permission_codes is not None:
        wanted = expand_with_required(_clean_codes(permission_codes))
        current = set(role.permissions.values_list("code", flat=True))
        # فقط مجوزهای تازه‌اضافه‌شده بررسی می‌شوند
        assert_can_grant(actor=actor, store=role.store, codes=wanted - current)
        role.permissions.set(_load_permissions(wanted))
        added = sorted(wanted - current)
        removed = sorted(current - wanted)
        if added:
            changes["added"] = added
        if removed:
            changes["removed"] = removed

    if changes:
        log_event(
            action="role.updated",
            actor=actor,
            store=role.store,
            target=role,
            metadata=changes,
        )

    return role

@transaction.atomic
def delete_store_role(*, role, actor=None):
    role = _lock_role(role)
    _ensure_editable(role)

    if StoreMembership.objects.filter(role=role).exists():
        raise RoleInUseError()

    # دعوت‌نامهٔ در انتظار هم یعنی نقش در حال استفاده است
    if role.invitations.filter(status="pending").exists():
        raise RoleInUseError(
            "این نقش در یک دعوت‌نامهٔ در انتظار استفاده شده است. "
            "اول آن دعوت‌نامه را لغو کنید."
        )

    # دعوت‌های تمام‌شده فقط سابقه‌اند؛ بدون حذفشان PROTECT خطای ۵۰۰ می‌دهد
    role.invitations.all().delete()

    log_event(
        action="role.deleted",
        actor=actor,
        store=role.store,
        target=role,
        metadata={"name": role.name},
    )
    role.delete()