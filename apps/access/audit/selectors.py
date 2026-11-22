from apps.core.models import AuditLog


def list_store_audit_logs(store, *, action=None):
    """لاگ‌های همین فروشگاه، جدیدترین اول. فیلتر اختیاری روی action."""
    queryset = AuditLog.objects.filter(store_id=store.pk).select_related("actor")
    if action:
        queryset = queryset.filter(action=action)
    return queryset