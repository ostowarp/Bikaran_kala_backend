from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer

from .services import SKU_MAX


class StoreProductCreateSerializer(StrictSerializer):
    """barcode فقط برای کالای پنهان (پیش‌نویس فروشگاه دیگر) لازم است."""

    variant_id = serializers.IntegerField(min_value=1)
    sku = serializers.CharField(
        max_length=SKU_MAX, required=False, allow_blank=True, default=""
    )
    barcode = serializers.CharField(
        max_length=32, required=False, allow_null=True, default=None
    )


class StoreProductUpdateSerializer(StrictSerializer):
    sku = serializers.CharField(max_length=SKU_MAX, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)