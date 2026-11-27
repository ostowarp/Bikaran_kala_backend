from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import ProductImage


def get_image_for_admin(image_id):
    """عکس را با شناسه می‌خواند؛ نبودن ⇒ ۴۰۴."""
    image = ProductImage.objects.filter(pk=image_id).first()
    if image is None:
        raise CatalogItemNotFoundError("تصویر پیدا نشد.")
    return image