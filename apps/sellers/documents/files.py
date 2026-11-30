"""بررسی فایل مدرک فروشنده: عکس (JPEG، PNG، WebP) یا PDF تا ۵ مگابایت."""

import uuid

from apps.catalog.common.images import clean_image
from apps.catalog.exceptions import CatalogValidationError

DOCUMENT_MAX_BYTES = 5 * 1024 * 1024
_PDF_START = b"%PDF-"


def clean_document_file(file):
    """فایل را از روی محتوا می‌سنجد و با نام تصادفی برمی‌گرداند.

    به نام و پسوند فایل کاربر اعتماد نمی‌کند. مشکل فایل ⇒ CatalogValidationError.
    """
    if file is None or not getattr(file, "size", 0):
        raise CatalogValidationError("فایل مدرک خالی است.")

    file.seek(0)
    start = file.read(len(_PDF_START))
    file.seek(0)

    if start == _PDF_START:
        if file.size > DOCUMENT_MAX_BYTES:
            raise CatalogValidationError("حجم مدرک نباید بیشتر از ۵ مگابایت باشد.")
        file.name = f"{uuid.uuid4().hex}.pdf"
        return file

    return clean_image(file, max_bytes=DOCUMENT_MAX_BYTES, label="مدرک")