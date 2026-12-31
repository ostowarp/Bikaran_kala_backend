"""Serializers for coupon API."""
from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer
from apps.discounts.models import Coupon


class CouponCodeField(serializers.CharField):
    """Coupon code: normalized to uppercase."""

    def to_internal_value(self, data):
        return super().to_internal_value(data.upper())


class CouponCreateSerializer(StrictSerializer):
    code = CouponCodeField(max_length=32)
    scope = serializers.ChoiceField(choices=Coupon.Scope.choices, required=False)
    target_type = serializers.ChoiceField(choices=Coupon.Target.choices)
    target_store = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    target_product = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    target_category = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    discount_type = serializers.ChoiceField(choices=Coupon.DiscountType.choices)
    percent = serializers.IntegerField(min_value=1, max_value=99, required=False, allow_null=True)
    fixed_amount = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    max_discount_amount = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    min_order_amount = serializers.IntegerField(min_value=0, default=0)
    max_uses = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    max_uses_per_user = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    starts_at = serializers.DateTimeField(required=False, allow_null=True)
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    is_active = serializers.BooleanField(default=True)

    def validate(self, attrs):
        target_type = attrs["target_type"]

        if target_type == Coupon.Target.ORDER:
            if any(attrs.get(f) for f in ["target_store", "target_product", "target_category"]):
                raise serializers.ValidationError("برای هدف 'کل سفارش' هیچ هدف خاصی نباید انتخاب شود.")
        elif target_type == Coupon.Target.STORE:
            if not attrs.get("target_store"):
                raise serializers.ValidationError({"target_store": "فروشگاه هدف الزامی است."})
        elif target_type == Coupon.Target.PRODUCT:
            if not attrs.get("target_product"):
                raise serializers.ValidationError({"target_product": "کالای هدف الزامی است."})
        elif target_type == Coupon.Target.CATEGORY:
            if not attrs.get("target_category"):
                raise serializers.ValidationError({"target_category": "دسته هدف الزامی است."})

        dtype = attrs["discount_type"]
        if dtype == Coupon.DiscountType.PERCENT:
            if not attrs.get("percent"):
                raise serializers.ValidationError({"percent": "درصد تخفیف الزامی است."})
            if attrs.get("fixed_amount"):
                raise serializers.ValidationError({"fixed_amount": "برای تخفیف درصدی مبلغ ثابت نباید باشد."})
        else:
            if not attrs.get("fixed_amount"):
                raise serializers.ValidationError({"fixed_amount": "مبلغ ثابت تخفیف الزامی است."})
            if attrs.get("percent"):
                raise serializers.ValidationError({"percent": "برای تخفیف مبلغ ثابت درصد نباید باشد."})

        return attrs


class CouponUpdateSerializer(StrictSerializer):
    code = serializers.CharField(read_only=True, required=False)
    store = serializers.IntegerField(read_only=True, required=False)
    percent = serializers.IntegerField(min_value=1, max_value=99, required=False, allow_null=True)
    fixed_amount = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    max_discount_amount = serializers.IntegerField(min_value=0, required=False, allow_null=True)
    min_order_amount = serializers.IntegerField(min_value=0, required=False)
    max_uses = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    max_uses_per_user = serializers.IntegerField(min_value=1, required=False, allow_null=True)
    starts_at = serializers.DateTimeField(required=False, allow_null=True)
    ends_at = serializers.DateTimeField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs):
        # discount_type cannot be changed
        return attrs


class CouponSerializer(serializers.ModelSerializer):
    class Meta:
        model = Coupon
        fields = (
            "id", "code", "scope", "store", "target_type",
            "target_store", "target_product", "target_category",
            "discount_type", "percent", "fixed_amount", "max_discount_amount",
            "min_order_amount", "max_uses", "max_uses_per_user", "used_count",
            "starts_at", "ends_at", "is_active",
            "created_by", "created_at", "updated_at",
        )
        read_only_fields = fields