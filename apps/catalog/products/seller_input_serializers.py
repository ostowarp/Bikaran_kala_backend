from rest_framework import serializers

from apps.catalog.models import Brand, Category, Unit

from .input_serializers import StrictSerializer, _relation


class SellerProductCreateSerializer(StrictSerializer):
    """ساخت کالا توسط فروشنده: فقط نام اجباری است.

    status و is_active عمداً نیستند؛ کالای فروشنده همیشه پیش‌نویس ساخته می‌شود.
    """

    name = serializers.CharField(max_length=255)
    english_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    brand = _relation(Brand, required=False, default=None)
    category = _relation(Category, required=False, default=None)
    unit = _relation(Unit, required=False, default=None)
    description = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default=""
    )


class SellerProductUpdateSerializer(StrictSerializer):
    """ویرایش کالا توسط فروشنده (با partial=True). status و is_active ندارد."""

    name = serializers.CharField(max_length=255, required=False)
    english_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    brand = _relation(Brand, required=False)
    category = _relation(Category, required=False)
    unit = _relation(Unit, required=False)
    description = serializers.CharField(
        max_length=5000, required=False, allow_blank=True
    )