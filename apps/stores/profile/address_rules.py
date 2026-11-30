import re

from rest_framework import serializers

from apps.catalog.common.text import normalize_persian_text

# رقم‌های فارسی (۰۶F۰) و عربی (۰۶۶۰) به انگلیسی
_DIGITS = str.maketrans(
    {chr(zero + i): str(i) for zero in (0x06F0, 0x0660) for i in range(10)}
)
_POSTAL_JUNK = re.compile(r"[\s\-]")
_POSTAL_PATTERN = re.compile(r"[0-9]{10}")


def clean_place_name(value):
    """نام استان یا شهر: فاصله‌های اضافه حذف و «ي/ك» عربی فارسی می‌شود."""
    return normalize_persian_text(value)


def clean_postal_code(value):
    """کد پستی را به ۱۰ رقم انگلیسی تبدیل می‌کند. خالی یعنی پاک‌کردن."""
    text = _POSTAL_JUNK.sub("", str(value or "").translate(_DIGITS))
    if not text:
        return ""
    if not _POSTAL_PATTERN.fullmatch(text):
        raise serializers.ValidationError("کد پستی باید دقیقاً ۱۰ رقم باشد.")
    return text


class AddressValidationMixin:
    """سه متد اعتبارسنجی مشترک بین serializer ساخت و ویرایش فروشگاه."""

    def validate_province(self, value):
        return clean_place_name(value)

    def validate_city(self, value):
        return clean_place_name(value)

    def validate_postal_code(self, value):
        return clean_postal_code(value)