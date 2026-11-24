from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import ProductVariant


def get_variant_for_admin(variant_id):
    """واریانت را با کالایش می‌خواند. اگر نبود، خطای ۴۰۴."""
    try:
        return ProductVariant.objects.select_related("product").get(pk=variant_id)
    except ProductVariant.DoesNotExist:
        raise CatalogItemNotFoundError("واریانت پیدا نشد.")