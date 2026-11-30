from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.discounts.models import Discount


class DiscountCreateSerializer(StrictSerializer):
    """قانون‌های درصد، کانال و زمان در سرویس بررسی می‌شوند."""

    store_product = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    store_category = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    percent = serializers.IntegerField()
    starts_at = serializers.DateTimeField(
        required=False, allow_null=True, default=None
    )
    ends_at = serializers.DateTimeField(
        required=False, allow_null=True, default=None
    )
    channel = serializers.ChoiceField(
        choices=Discount.Channel.choices,
        required=False,
        default=Discount.Channel.ALL,
    )


class DiscountUpdateSerializer(StrictSerializer):
    percent = serializers.IntegerField(required=False)
    starts_at = serializers.DateTimeField(required=False, allow_null=True)
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    channel = serializers.ChoiceField(
        choices=Discount.Channel.choices, required=False
    )
    is_active = serializers.BooleanField(required=False)