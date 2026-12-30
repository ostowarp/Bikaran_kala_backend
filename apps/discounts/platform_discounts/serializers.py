from rest_framework import serializers

from apps.discounts.models import PlatformDiscount
from apps.discounts.store_discounts.selectors import is_current


class PlatformDiscountSerializer(serializers.ModelSerializer):
    """خروجی یک تخفیف پلتفرم. is_current یعنی «الان اثر دارد»."""

    target_name = serializers.SerializerMethodField()
    is_current = serializers.SerializerMethodField()

    class Meta:
        model = PlatformDiscount
        fields = [
            "id",
            "target_type",
            "catalog_product",
            "category",
            "target_name",
            "percent",
            "starts_at",
            "ends_at",
            "is_active",
            "is_current",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_target_name(self, obj):
        if obj.target_type == PlatformDiscount.Target.PRODUCT:
            return obj.catalog_product.name
        if obj.target_type == PlatformDiscount.Target.CATEGORY:
            return obj.category.name
        return ""

    def get_is_current(self, obj):
        return is_current(obj)