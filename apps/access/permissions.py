from rest_framework.exceptions import NotFound, PermissionDenied

from apps.stores.models import Store

from . import services


def get_store_for_member(user, store_id):
    """
    فروشگاه را برمی‌گرداند، به شرطی که کاربر به آن ربط داشته باشد.
    در غیر این صورت 404 (تا وجود فروشگاه‌های دیگران لو نرود).
    """
    store = Store.objects.select_related("seller").filter(pk=store_id).first()
    if store is None or not services.has_store_access(user, store):
        raise NotFound("فروشگاه مورد نظر یافت نشد.")
    return store


def get_store_with_permission(user, store_id, code):
    """مثل بالا، ولی علاوه بر آن مجوز مشخصی را هم می‌خواهد (در غیر این صورت 403)."""
    store = get_store_for_member(user, store_id)
    if not services.has_store_permission(user, store, code):
        raise PermissionDenied("شما اجازه‌ی انجام این کار را ندارید.")
    return store