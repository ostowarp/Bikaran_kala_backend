from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import ProductVariant
from apps.catalog.products.selectors import get_product_for_store


def get_variant_for_admin(variant_id):
    """واریانت را با کالایش می‌خواند. اگر نبود، خطای ۴۰۴."""
    try:
        return ProductVariant.objects.select_related("product").get(pk=variant_id)
    except ProductVariant.DoesNotExist:
        raise CatalogItemNotFoundError("واریانت پیدا نشد.")


def get_variant_for_store(store, variant_id):
    """واریانت را برای یک فروشگاه می‌خواند.

    اگر کالای این واریانت برای فروشگاه دیدنی نباشد، خطای ۴۰۴ می‌دهد.
    """
    variant = get_variant_for_admin(variant_id)
    get_product_for_store(store, variant.product_id)
    return variant