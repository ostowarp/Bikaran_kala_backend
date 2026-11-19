"""
کمک‌تابع‌های لایه API برای کنترل دسترسی و جلوگیری از IDOR:
- فروشگاه: بیرونی → 404، عضو بدون مجوز → 403
- پلتفرم (ادمین): بدون مجوز → 403
"""
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.stores.models import Store

from .checks import has_platform_permission, has_store_access, has_store_permission


def get_store_for_member(user, store_id):
    """فقط برای صاحب فروشگاه یا عضو فعال. بیرونی 404 می‌گیرد."""
    store = Store.objects.select_related("seller").filter(pk=store_id).first()
    if store is None or not has_store_access(user, store):
        raise NotFound("فروشگاه پیدا نشد.")
    return store


def get_store_with_permission(user, store_id, permission_code):
    """
    فروشگاه را فقط اگر کاربر عضو آن باشد و آن مجوز را داشته باشد برمی‌گرداند.
    بیرونی → 404، عضو بدون مجوز → 403.
    """
    store = get_store_for_member(user, store_id)
    if not has_store_permission(user, store, permission_code):
        raise PermissionDenied("شما مجوز انجام این کار را ندارید.")
    return store


def require_platform_permission(user, permission_code):
    """برای APIهای پنل ادمین پلتفرم. بدون مجوز → 403."""
    if not has_platform_permission(user, permission_code):
        raise PermissionDenied("شما مجوز انجام این کار را ندارید.")