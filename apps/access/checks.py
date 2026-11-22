"""
نگهبان دسترسی (Permission checks).

قانون‌ها:
  - کاربر ناشناس یا غیرفعال → همیشه «نه»
  - ادمین کل (superuser) → همه‌چیز
  - صاحب فروشگاه (Seller.owner) → همه‌ی مجوزهای آن فروشگاه
  - عضو فعال → فقط مجوزهای نقشش
"""
from .exceptions import UnknownPermissionError
from .models import PlatformMembership, StoreMembership
from .registry.catalog import PLATFORM_CODES, STORE_CODES


def _is_active_user(user):
    return bool(
        user is not None
        and getattr(user, "is_authenticated", False)
        and getattr(user, "is_active", False)
    )


def is_store_owner(user, store):
    return store.seller.owner_id == user.pk


def get_active_store_membership(user, store):
    return (
        StoreMembership.objects.filter(store=store, user=user, is_active=True)
        .select_related("role")
        .first()
    )


def get_active_platform_membership(user):
    return (
        PlatformMembership.objects.filter(user=user, is_active=True)
        .select_related("role")
        .first()
    )


# ---------- فروشگاه ----------

def has_store_access(user, store):
    """آیا کاربر به این فروشگاه راه دارد؟ (ادمین کل، صاحب یا عضو فعال)"""
    if not _is_active_user(user):
        return False
    if user.is_superuser or is_store_owner(user, store):
        return True
    return get_active_store_membership(user, store) is not None


def get_user_store_permission_codes(user, store):
    """مجموعه‌ی کد مجوزهای کاربر در این فروشگاه."""
    if not _is_active_user(user):
        return set()
    if user.is_superuser or is_store_owner(user, store):
        return set(STORE_CODES)

    membership = get_active_store_membership(user, store)
    if membership is None:
        return set()
    return set(membership.role.permissions.values_list("code", flat=True))


def has_store_permission(user, store, code):
    if code not in STORE_CODES:
        raise UnknownPermissionError(f"Unknown store permission code: {code}")

    if not _is_active_user(user):
        return False
    if user.is_superuser or is_store_owner(user, store):
        return True

    membership = get_active_store_membership(user, store)
    if membership is None:
        return False
    return membership.role.permissions.filter(code=code).exists()


# ---------- پلتفرم ----------

def get_user_platform_permission_codes(user):
    if not _is_active_user(user):
        return set()
    if user.is_superuser:
        return set(PLATFORM_CODES)

    membership = get_active_platform_membership(user)
    if membership is None:
        return set()
    return set(membership.role.permissions.values_list("code", flat=True))


def has_platform_permission(user, code):
    if code not in PLATFORM_CODES:
        raise UnknownPermissionError(f"Unknown platform permission code: {code}")

    if not _is_active_user(user):
        return False
    if user.is_superuser:
        return True

    membership = get_active_platform_membership(user)
    if membership is None:
        return False
    return membership.role.permissions.filter(code=code).exists()