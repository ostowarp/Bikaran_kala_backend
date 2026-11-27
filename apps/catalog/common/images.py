import uuid

from PIL import Image

from apps.catalog.exceptions import CatalogValidationError

# قالب واقعی تصویر (از محتوا) ⇒ پسوند نهایی. MPO همان JPEG گوشی‌هاست.
ALLOWED_FORMATS = {"JPEG": "jpg", "MPO": "jpg", "PNG": "png", "WEBP": "webp"}
MAX_SIDE_PIXELS = 4096
LOGO_MAX_BYTES = 1024 * 1024
PRODUCT_IMAGE_MAX_BYTES = 2 * 1024 * 1024


def _invalid(label):
    return CatalogValidationError(
        f"{label} باید یک تصویر سالم با قالب JPEG، PNG یا WebP باشد."
    )


def clean_image(file, *, max_bytes, label="تصویر"):
    """فایل آپلودشده را از روی محتوا می‌سنجد و با نام تصادفی برمی‌گرداند.

    به نام و پسوند فایل کاربر اعتماد نمی‌کند. اگر مشکلی باشد
    CatalogValidationError می‌دهد.
    """
    if file is None or not getattr(file, "size", 0):
        raise CatalogValidationError(f"فایل {label} خالی است.")
    if file.size > max_bytes:
        megabytes = max_bytes / (1024 * 1024)
        raise CatalogValidationError(
            f"حجم {label} نباید بیشتر از {megabytes:g} مگابایت باشد."
        )
    # Pillow با فایل خراب انواع خطاها می‌دهد؛ هر شکستی یعنی تصویر نامعتبر
    try:
        file.seek(0)
        with Image.open(file) as image:
            image_format = image.format
            width, height = image.size
    except Exception:
        raise _invalid(label) from None
    if image_format not in ALLOWED_FORMATS:
        raise _invalid(label)
    if max(width, height) > MAX_SIDE_PIXELS:
        raise CatalogValidationError(
            f"طول و عرض {label} نباید بیشتر از {MAX_SIDE_PIXELS} پیکسل باشد."
        )
    # بار کامل: فایل نیمه‌کاره یا خراب اینجا رد می‌شود
    try:
        file.seek(0)
        with Image.open(file) as image:
            image.load()
    except Exception:
        raise _invalid(label) from None
    file.seek(0)
    file.name = f"{uuid.uuid4().hex}.{ALLOWED_FORMATS[image_format]}"
    return file