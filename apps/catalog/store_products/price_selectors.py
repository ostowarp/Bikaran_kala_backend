from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import PriceHistory, PriceKind


def list_price_history(store, store_product, *, kind=None):
    """تاریخچهٔ قیمت یک کالای فروشگاه، تازه‌ترین اول.

    کالای فروشگاه دیگر مثل نبودن است (۴۰۴). kind اختیاری است.
    """
    if store_product.store_id != store.pk:
        raise CatalogItemNotFoundError("کالای فروشگاه پیدا نشد.")
    queryset = PriceHistory.objects.filter(store_product=store_product).select_related(
        "old_currency", "new_currency", "changed_by"
    )
    if kind is not None:
        if kind not in PriceKind.values:
            raise CatalogValidationError("نوع قیمت معتبر نیست.")
        queryset = queryset.filter(kind=kind)
    return queryset