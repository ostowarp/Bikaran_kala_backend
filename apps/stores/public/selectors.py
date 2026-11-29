from apps.sellers.models import SellerStatus
from apps.stores.models import Store, StoreStatus


def get_public_store_by_slug(slug):
    """فروشگاه فعال با فروشندهٔ فعال؛ در غیر این صورت None (صفحهٔ عمومی ۴۰۴ می‌دهد)."""
    return (
        Store.objects.filter(
            slug=slug,
            status=StoreStatus.ACTIVE,
            seller__status=SellerStatus.ACTIVE,
        )
        .select_related("business_category")
        .first()
    )
