"""
سرویس اعضا: اضافه/غیرفعال کردن عضو فروشگاه + نقش پلتفرم.
"""
from django.db import IntegrityError, transaction
from apps.core.audit import log_event

from apps.access.checks import (
    get_user_platform_permission_codes,
    get_user_store_permission_codes,
    is_store_owner,
)
from apps.access.exceptions import (
    CannotChangeOwnMembershipError,
    InvalidRoleError,
    MemberAlreadyExistsError,
    MemberNotActiveError,
    MemberNotFoundError,
    OwnerCannotBeMemberError,
    PrivilegeEscalationError,
)
from apps.access.models import PlatformMembership, StoreMembership
from apps.access.registry.types import PLATFORM, STORE
from apps.access.roles.services import assert_can_grant


def _role_codes(role):
    return set(role.permissions.values_list("code", flat=True))


def _check_role_for_store(role, store):
    """نقش باید از نوع فروشگاه باشد: آماده یا متعلق به همین فروشگاه."""
    if role.scope != STORE or role.store_id not in (None, store.pk):
        raise InvalidRoleError()


def _check_role_for_platform(role):
    if role.scope != PLATFORM or role.store_id is not None:
        raise InvalidRoleError()


def _is_exempt(actor, store):
    return actor.is_superuser or (store is not None and is_store_owner(actor, store))


# ---------- اعضای فروشگاه ----------
@transaction.atomic
def add_store_member(*, store, user, role, invited_by=None):
    _check_role_for_store(role, store)

    if is_store_owner(user, store):
        raise OwnerCannotBeMemberError()

    assert_can_grant(actor=invited_by, store=store, codes=_role_codes(role))

    existing = (
        StoreMembership.objects.select_for_update()
        .filter(store=store, user=user)
        .first()
    )

    if existing is None:
        try:
            with transaction.atomic():
                membership = StoreMembership.objects.create(
                    store=store,
                    user=user,
                    role=role,
                    is_active=True,
                    invited_by=invited_by,
                )
        except IntegrityError:
            raise MemberAlreadyExistsError()
        reactivated = False
    else:
        if existing.is_active:
            raise MemberAlreadyExistsError()
        existing.role = role
        existing.is_active = True
        existing.invited_by = invited_by
        existing.save(update_fields=["role", "is_active", "invited_by", "updated_at"])
        membership = existing
        reactivated = True

    log_event(
        action="member.added",
        actor=invited_by,
        store=store,
        target=membership,
        metadata={
            "user_id": user.pk,
            "role": role.name,
            "reactivated": reactivated,
        },
    )
    return membership

@transaction.atomic
def deactivate_store_member(*, store, user, actor=None):
    if actor is not None and actor.pk == user.pk:
        raise CannotChangeOwnMembershipError()
    membership = (
        StoreMembership.objects.select_for_update(of=("self",))
        .select_related("role")
        .filter(store=store, user=user)
        .first()
    )
    if membership is None:
        raise MemberNotFoundError()

    if not membership.is_active:
        return membership  # قبلاً غیرفعال شده

    if actor is not None and not _is_exempt(actor, store):
        stronger = _role_codes(membership.role) - get_user_store_permission_codes(
            actor, store
        )
        if stronger:
            raise PrivilegeEscalationError(
                "نمی‌توانید عضوی را غیرفعال کنید که دسترسی‌اش از شما بیشتر است."
            )

    membership.is_active = False
    membership.save(update_fields=["is_active", "updated_at"])
    log_event(
        action="member.deactivated",
        actor=actor,
        store=store,
        target=membership,
        metadata={"user_id": user.pk, "role": membership.role.name},
    )
    return membership

@transaction.atomic
def change_store_member_role(*, store, user, role, actor=None):
    """نقش یک عضو فعال را عوض می‌کند. مجوز لازم در لایهٔ API بررسی می‌شود."""
    if actor is not None and actor.pk == user.pk:
        raise CannotChangeOwnMembershipError()
    _check_role_for_store(role, store)
    membership = (
        StoreMembership.objects.select_for_update(of=("self",))
        .select_related("role")
        .filter(store=store, user=user)
        .first()
    )
    if membership is None:
        raise MemberNotFoundError()
    if not membership.is_active:
        raise MemberNotActiveError()
    if membership.role_id == role.pk:
        return membership  # تغییری نیست
    old_role_name = membership.role.name
    membership.role = role
    membership.save(update_fields=["role", "updated_at"])
    log_event(
        action="member.role_changed",
        actor=actor,
        store=store,
        target=membership,
        metadata={
            "user_id": user.pk,
            "old_role": old_role_name,
            "new_role": role.name,
        },
    )
    return membership

# ---------- کارکنان پلتفرم ----------

def _assert_platform_codes_allowed(actor, codes):
    if actor is None or actor.is_superuser:
        return
    if set(codes) - get_user_platform_permission_codes(actor):
        raise PrivilegeEscalationError()


@transaction.atomic
def set_platform_role(*, user, role, actor=None):
    _check_role_for_platform(role)
    _assert_platform_codes_allowed(actor, _role_codes(role))

    existing = (
        PlatformMembership.objects.select_for_update(of=("self",))
        .select_related("role")
        .filter(user=user)
        .first()
    )

    if existing is not None and existing.is_active:
        # تغییر نقش کسی که قدرتش از ما بیشتر است هم بالا کشیدن حساب می‌شود
        _assert_platform_codes_allowed(actor, _role_codes(existing.role))

    membership, _ = PlatformMembership.objects.update_or_create(
        user=user, defaults={"role": role, "is_active": True}
    )
    log_event(
        action="platform.role_set",
        actor=actor,
        target=membership,
        metadata={"user_id": user.pk, "role": role.name},
    )
    return membership


@transaction.atomic
def deactivate_platform_member(*, user, actor=None):
    membership = (
        PlatformMembership.objects.select_for_update(of=("self",))
        .select_related("role")
        .filter(user=user)
        .first()
    )
    if membership is None:
        raise MemberNotFoundError()

    if not membership.is_active:
        return membership

    _assert_platform_codes_allowed(actor, _role_codes(membership.role))

    membership.is_active = False
    membership.save(update_fields=["is_active", "updated_at"])
    log_event(
        action="platform.member_deactivated",
        actor=actor,
        target=membership,
        metadata={"user_id": user.pk, "role": membership.role.name},
    )
    return membership