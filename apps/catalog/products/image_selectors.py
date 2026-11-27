from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import ProductImage
from .selectors import get_product_for_store


def get_image_for_admin(image_id):
    """عکس را با شناسه می‌خواند؛ نبودن ⇒ ۴۰۴."""
    image = ProductImage.objects.filter(pk=image_id).first()
    if image is None:
        raise CatalogItemNotFoundError("تصویر پیدا نشد.")
    return image


def get_image_for_store(store, image_id):
    """عکس را برای یک فروشگاه می‌خواند.

    اگر کالای این عکس برای فروشگاه دیدنی نباشد، خطای ۴۰۴ می‌دهد.
    """
    image = get_image_for_admin(image_id)
    get_product_for_store(store, image.product_id)
    return image