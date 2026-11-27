from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.pricing.models import Currency

from .services import SKU_MAX, WARRANTY_DAYS_MAX, WARRANTY_PROVIDER_MAX


class StoreProductCreateSerializer(StrictSerializer):
    """barcode فقط برای کالای پنهان (پیش‌نویس فروشگاه دیگر) لازم است."""

    variant_id = serializers.IntegerField(min_value=1)
    sku = serializers.CharField(
        max_length=SKU_MAX, required=False, allow_blank=True, default=""
    )
    barcode = serializers.CharField(
        max_length=32, required=False, allow_null=True, default=None
    )
    tax_class_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True
    )
    warranty_days = serializers.IntegerField(
        min_value=0, max_value=WARRANTY_DAYS_MAX, required=False
    )
    warranty_provider = serializers.CharField(
        max_length=WARRANTY_PROVIDER_MAX,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    store_category_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
        max_length=50,
    )


class StoreProductUpdateSerializer(StrictSerializer):
    sku = serializers.CharField(max_length=SKU_MAX, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)
    online_enabled = serializers.BooleanField(required=False)
    tax_class_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True
    )
    warranty_days = serializers.IntegerField(
        min_value=0, max_value=WARRANTY_DAYS_MAX, required=False
    )
    warranty_provider = serializers.CharField(
        max_length=WARRANTY_PROVIDER_MAX,
        required=False,
        allow_blank=True,
        allow_null=True,
    )
    store_category_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1),
        required=False,
        allow_empty=True,
        max_length=50,
    )


class StorePriceSetSerializer(StrictSerializer):
    """amount متن یا عدد است؛ قاعدهٔ اعشار و بزرگی را سرویس set_price می‌سنجد."""

    amount = serializers.CharField(max_length=40)
    currency_id = serializers.PrimaryKeyRelatedField(
        source="currency", queryset=Currency.objects.all()
    )