from rest_framework import serializers

from apps.catalog.models import Barcode

from .input_serializers import StrictSerializer

CODE_MAX = 50


class StrictCharField(serializers.CharField):
    """فقط رشته می‌پذیرد تا صفر ابتدای بارکد با تبدیل عدد گم نشود."""

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class BarcodeCreateSerializer(StrictSerializer):
    code = StrictCharField(max_length=CODE_MAX)


class VariantBarcodeSerializer(StrictSerializer):
    code = StrictCharField(max_length=CODE_MAX, required=False)
    barcode_id = serializers.PrimaryKeyRelatedField(
        queryset=Barcode.objects.all(), source="barcode", required=False
    )
    is_primary = serializers.BooleanField(default=False)

    def validate(self, attrs):
        if ("code" in attrs) == ("barcode" in attrs):
            raise serializers.ValidationError(
                "دقیقاً یکی از «code» یا «barcode_id» را بفرستید."
            )
        return attrs