"""Serializers of the Tipax shipment API of a store."""

from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.pricing.models import TipaxShipment

INT32_MAX = 2147483647
COORDINATE_MAX_LENGTH = 32


def _code_field():
    return serializers.IntegerField(min_value=0, max_value=INT32_MAX)


class TipaxShipmentRequestSerializer(StrictSerializer):
    """The choices for one shipment. Nothing has a default."""

    service_id = _code_field()
    payment_type = _code_field()
    pickup_type = _code_field()
    distribution_type = _code_field()
    package_content_id = _code_field()
    pack_type = _code_field()
    origin_latitude = serializers.CharField(
        max_length=COORDINATE_MAX_LENGTH
    )
    origin_longitude = serializers.CharField(
        max_length=COORDINATE_MAX_LENGTH
    )


class TipaxShipmentSerializer(serializers.ModelSerializer):
    """One shipment row as the API returns it."""

    class Meta:
        model = TipaxShipment
        fields = [
            "id",
            "invoice",
            "store",
            "status",
            "secondary_trace_code",
            "tracking_code",
            "correlation_id",
            "error_message",
            "origin_latitude",
            "origin_longitude",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields