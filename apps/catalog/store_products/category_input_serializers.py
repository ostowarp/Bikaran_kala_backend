from rest_framework import serializers

from apps.catalog.products.input_serializers import StrictSerializer

SORT_ORDER_MAX = 1_000_000


class StoreCategoryCreateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=100)
    parent_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True, default=None
    )
    sort_order = serializers.IntegerField(
        min_value=0, max_value=SORT_ORDER_MAX, required=False, default=0
    )


class StoreCategoryUpdateSerializer(StrictSerializer):
    """parent_id=null یعنی انتقال به ریشه؛ نبودن کلید یعنی بدون تغییر."""

    name = serializers.CharField(max_length=100, required=False)
    parent_id = serializers.IntegerField(
        min_value=1, required=False, allow_null=True
    )
    sort_order = serializers.IntegerField(
        min_value=0, max_value=SORT_ORDER_MAX, required=False
    )
    is_active = serializers.BooleanField(required=False)