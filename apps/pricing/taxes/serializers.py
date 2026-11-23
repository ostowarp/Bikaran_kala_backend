from rest_framework import serializers

from apps.pricing.models import TaxClass, TaxRate
from apps.pricing.taxes.selectors import IN_STORE, ONLINE, get_current_tax_rate


class TaxClassSerializer(serializers.ModelSerializer):
    current_rate_in_store = serializers.SerializerMethodField()
    current_rate_online = serializers.SerializerMethodField()

    class Meta:
        model = TaxClass
        fields = [
            "id", "name", "description", "is_active",
            "current_rate_in_store", "current_rate_online",
        ]
        read_only_fields = fields

    def get_current_rate_in_store(self, obj):
        value = get_current_tax_rate(obj, IN_STORE)
        return None if value is None else str(value)

    def get_current_rate_online(self, obj):
        value = get_current_tax_rate(obj, ONLINE)
        return None if value is None else str(value)


class TaxClassCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    description = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    is_active = serializers.BooleanField(required=False, default=True)


class TaxClassUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    description = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)


class TaxRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = TaxRate
        fields = [
            "id", "tax_class", "rate_percent_in_store", "rate_percent_online",
            "effective_from", "created_by", "created_at",
        ]
        read_only_fields = fields


class TaxRateCreateSerializer(serializers.Serializer):
    rate_percent_in_store = serializers.DecimalField(
        max_digits=5, decimal_places=2, min_value=0, max_value=100
    )
    rate_percent_online = serializers.DecimalField(
        max_digits=5,
        decimal_places=2,
        min_value=0,
        max_value=100,
        required=False,
        allow_null=True,
    )
    effective_from = serializers.DateTimeField(required=False)