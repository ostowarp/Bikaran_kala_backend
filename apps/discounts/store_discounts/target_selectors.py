from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.models import StoreCategory, StoreProduct


def find_store_product(store, store_product_id):
    """کالای فروشگاه از بدنهٔ درخواست؛ نبودن یا مال فروشگاه دیگر ⇒ ۴۰۰."""
    store_product = StoreProduct.objects.filter(
        store=store, pk=store_product_id
    ).first()
    if store_product is None:
        raise CatalogValidationError("کالای فروشگاه پیدا نشد.")
    return store_product


def find_store_category(store, store_category_id):
    """دستهٔ فروشگاه از بدنهٔ درخواست؛ نبودن یا مال فروشگاه دیگر ⇒ ۴۰۰."""
    store_category = StoreCategory.objects.filter(
        store=store, pk=store_category_id
    ).first()
    if store_category is None:
        raise CatalogValidationError("دستهٔ فروشگاه پیدا نشد.")
    return store_category