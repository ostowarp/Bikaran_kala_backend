from django.db.models import Q

from apps.access.models import Role, Scope


def list_store_roles(store):
    """نقش‌های آماده + نقش‌های اختصاصی همین فروشگاه (نه فروشگاه‌های دیگر)."""
    return (
        Role.objects.filter(scope=Scope.STORE)
        .filter(Q(store__isnull=True) | Q(store=store))
        .prefetch_related("permissions")
        .order_by("-is_system", "name")
    )