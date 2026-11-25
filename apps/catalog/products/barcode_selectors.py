from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import Barcode


def get_barcode_for_admin(barcode_id):
    """بارکد را با کالایش می‌خواند. اگر نبود، خطای ۴۰۴."""
    try:
        return Barcode.objects.select_related("product").get(pk=barcode_id)
    except Barcode.DoesNotExist:
        raise CatalogItemNotFoundError("بارکد پیدا نشد.") from None