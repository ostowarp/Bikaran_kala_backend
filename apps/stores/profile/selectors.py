from django.db.models import Q

from apps.access.models import StoreMembership

from apps.stores.models import Store


def get_stores_for_user(user):
    """فروشگاه‌هایی که کاربر صاحبشان است یا عضو فعالشان است."""
    member_store_ids = StoreMembership.objects.filter(
        user=user, is_active=True
    ).values("store_id")
    return Store.objects.filter(
        Q(seller__owner=user) | Q(pk__in=member_store_ids)
    ).select_related("business_category")


def get_store_by_id_for_user(*, user, store_id):
    """یک فروشگاه با آیدی؛ اگر کاربر صاحب یا عضو فعال نباشد None (ضد IDOR)."""
    return get_stores_for_user(user).filter(pk=store_id).first()
