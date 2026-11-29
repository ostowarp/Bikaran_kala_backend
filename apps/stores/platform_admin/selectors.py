from apps.stores.models import Store


def list_stores_for_admin(*, status=None):
    queryset = Store.objects.select_related("seller__owner").order_by(
        "-created_at", "-id"
    )
    if status:
        queryset = queryset.filter(status=status)
    return queryset


def get_store_for_admin(store_id):
    return Store.objects.select_related("seller__owner").filter(pk=store_id).first()
