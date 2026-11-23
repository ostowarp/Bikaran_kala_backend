from rest_framework import serializers

from apps.pricing.models import Currency, ExchangeRate


class CurrencySerializer(serializers.ModelSerializer):
    class Meta:
        model = Currency
        fields = [
            "id", "code", "name", "symbol", "decimal_places",
            "is_base", "is_active",
        ]
        read_only_fields = fields


class CurrencyCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=10)
    name = serializers.CharField(max_length=100)
    symbol = serializers.CharField(
        max_length=10, required=False, allow_blank=True, default=""
    )
    decimal_places = serializers.IntegerField(
        min_value=0, max_value=8, required=False, default=2
    )
    is_active = serializers.BooleanField(required=False, default=True)


class CurrencyUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    symbol = serializers.CharField(max_length=10, required=False, allow_blank=True)
    decimal_places = serializers.IntegerField(
        min_value=0, max_value=8, required=False
    )
    is_active = serializers.BooleanField(required=False)


class ExchangeRateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExchangeRate
        fields = [
            "id", "currency", "rate_to_irr", "effective_from",
            "created_by", "note", "created_at",
        ]
        read_only_fields = fields


class ExchangeRateCreateSerializer(serializers.Serializer):
    rate = serializers.DecimalField(max_digits=18, decimal_places=4)
    effective_from = serializers.DateTimeField(required=False)
    note = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    confirm = serializers.BooleanField(required=False, default=False)