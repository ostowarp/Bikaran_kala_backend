from rest_framework import serializers

from apps.pricing.currencies import selectors
from apps.pricing.models import Currency


class SellerCurrencySerializer(serializers.ModelSerializer):
    current_rate = serializers.SerializerMethodField()

    class Meta:
        model = Currency
        fields = [
            "id",
            "code",
            "name",
            "symbol",
            "decimal_places",
            "is_base",
            "current_rate",
        ]
        read_only_fields = fields

    def get_current_rate(self, obj):
        rate = selectors.get_current_rate(obj)
        return None if rate is None else str(rate)