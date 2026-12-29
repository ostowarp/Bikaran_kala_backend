from collections.abc import Mapping

from rest_framework import serializers

from apps.pricing.models import StorePricingSettings


class PricingSettingsSerializer(serializers.ModelSerializer):
    class Meta:
        model = StorePricingSettings
        fields = [
            "reprice_enabled",
            "reprice_interval_days",
            "rounding_unit",
            "prices_include_tax",
            "default_tax_class",
            "free_shipping_threshold_rial",
        ]
        read_only_fields = fields


class PricingSettingsUpdateSerializer(serializers.Serializer):
    reprice_enabled = serializers.BooleanField(required=False)
    reprice_interval_days = serializers.IntegerField(required=False)
    rounding_unit = serializers.IntegerField(required=False)
    prices_include_tax = serializers.BooleanField(required=False)
    default_tax_class = serializers.IntegerField(required=False, allow_null=True)
    free_shipping_threshold_rial = serializers.IntegerField(
        required=False, allow_null=True
    )

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError(
                    {name: "این فیلد قابل تغییر نیست." for name in sorted(unknown)}
                )
        return super().to_internal_value(data)

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "هیچ فیلدی برای تغییر ارسال نشده است."
            )
        return attrs