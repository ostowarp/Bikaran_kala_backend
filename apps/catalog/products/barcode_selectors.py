from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import Barcode
from apps.catalog.products.selectors import get_product_for_store


def get_barcode_for_admin(barcode_id):
    """بارکد را با کالایش می‌خواند. اگر نبود، خطای ۴۰۴."""
    try:
        return Barcode.objects.select_related("product").get(pk=barcode_id)
    except Barcode.DoesNotExist:
        raise CatalogItemNotFoundError("بارکد پیدا نشد.") from None


def get_barcode_for_store(store, barcode_id):
    """بارکد را برای یک فروشگاه می‌خواند.

    اگر کالای این بارکد برای فروشگاه دیدنی نباشد، خطای ۴۰۴ می‌دهد.
    """
    barcode = get_barcode_for_admin(barcode_id)
    get_product_for_store(store, barcode.product_id)
    return barcode