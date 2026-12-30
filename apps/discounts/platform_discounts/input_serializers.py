from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.discounts.models import PlatformDiscount


class PlatformDiscountCreateSerializer(StrictSerializer):
    """قانون‌های هدف، درصد و زمان در سرویس بررسی می‌شوند."""

    target_type = serializers.ChoiceField(
        choices=PlatformDiscount.Target.choices
    )
    catalog_product = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    category = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    percent = serializers.IntegerField()
    starts_at = serializers.DateTimeField(
        required=False, allow_null=True, default=None
    )
    ends_at = serializers.DateTimeField(
        required=False, allow_null=True, default=None
    )


class PlatformDiscountUpdateSerializer(StrictSerializer):
    percent = serializers.IntegerField(required=False)
    starts_at = serializers.DateTimeField(required=False, allow_null=True)
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)