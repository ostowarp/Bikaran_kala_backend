from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.pricing.models import ShippingRate

from .services import AMOUNT_LIMIT, PLACE_MAX_LENGTH


class ShippingRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShippingRate
        fields = [
            "id",
            "origin_province",
            "origin_city",
            "destination_province",
            "destination_city",
            "amount_rial",
            "is_active",
            "created_by",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields


def _place():
    return serializers.CharField(
        max_length=PLACE_MAX_LENGTH,
        required=False,
        allow_blank=True,
        default="",
    )


class ShippingRateCreateSerializer(StrictSerializer):
    origin_province = _place()
    origin_city = _place()
    destination_province = _place()
    destination_city = _place()
    amount_rial = serializers.IntegerField(min_value=0, max_value=AMOUNT_LIMIT)
    is_active = serializers.BooleanField(required=False, default=True)


class ShippingRateUpdateSerializer(StrictSerializer):
    amount_rial = serializers.IntegerField(
        min_value=0, max_value=AMOUNT_LIMIT, required=False
    )
    is_active = serializers.BooleanField(required=False)