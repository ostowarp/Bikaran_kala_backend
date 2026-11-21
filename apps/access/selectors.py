"""
Selectorهای access: فقط خواندن، بدون تغییر دادن داده.
"""
from django.db.models import Q

from .models import Role, Scope, StoreMembership
from .registry.catalog import ALL_MODULES
from .registry.types import PLATFORM, STORE


def list_store_members(store):
    return (
        StoreMembership.objects.filter(store=store)
        .select_related("user", "role")
        .order_by("-created_at")
    )


def list_store_roles(store):
    """نقش‌های آماده + نقش‌های اختصاصی همین فروشگاه (نه فروشگاه‌های دیگر)."""
    return (
        Role.objects.filter(scope=Scope.STORE)
        .filter(Q(store__isnull=True) | Q(store=store))
        .prefetch_related("permissions")
        .order_by("-is_system", "name")
    )


def get_permission_catalog(scope):
    """
    فهرست بخش‌بندی‌شده‌ی مجوزها از دفتر کل.
    scope: "store" یا "platform"
    خروجی: لیستی از بخش‌ها، هر بخش شامل code، label و permissions.
    """
    if scope not in (STORE, PLATFORM):
        raise ValueError(f"Unknown scope: {scope}")

    return [
        {
            "code": module.code,
            "label": module.label,
            "permissions": [
                {
                    "code": p.code,
                    "label": p.label,
                    "sensitive": p.sensitive,
                }
                for p in module.permissions
            ],
        }
        for module in ALL_MODULES
        if module.scope == scope
    ]