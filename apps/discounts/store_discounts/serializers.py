from rest_framework import serializers

from apps.discounts.models import Discount

from .selectors import TARGET_CATEGORY, TARGET_PRODUCT, is_current


class DiscountSerializer(serializers.ModelSerializer):
    """خروجی یک تخفیف. is_current یعنی «الان روی قیمت اثر دارد»."""

    target_type = serializers.SerializerMethodField()
    target_name = serializers.SerializerMethodField()
    is_current = serializers.SerializerMethodField()

    class Meta:
        model = Discount
        fields = [
            "id",
            "target_type",
            "store_product",
            "store_category",
            "target_name",
            "percent",
            "channel",
            "starts_at",
            "ends_at",
            "is_active",
            "is_current",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_target_type(self, obj):
        if obj.store_product_id is not None:
            return TARGET_PRODUCT
        return TARGET_CATEGORY

    def get_target_name(self, obj):
        if obj.store_product_id is None:
            return obj.store_category.name
        variant = obj.store_product.variant
        product_name = variant.product.name
        if variant.name:
            return f"{product_name} - {variant.name}"
        return product_name

    def get_is_current(self, obj):
        return is_current(obj)