"""Serializers of the platform shipping settings."""

from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer

from .services import AMOUNT_LIMIT


class ShippingSettingsSerializer(serializers.Serializer):
    default_amount_rial = serializers.IntegerField(
        read_only=True, allow_null=True
    )
    free_threshold_rial = serializers.IntegerField(
        read_only=True, allow_null=True
    )


class ShippingSettingsUpdateSerializer(StrictSerializer):
    default_amount_rial = serializers.IntegerField(
        min_value=0, max_value=AMOUNT_LIMIT, allow_null=True
    )
    free_threshold_rial = serializers.IntegerField(
        min_value=1, max_value=AMOUNT_LIMIT, allow_null=True
    )