from rest_framework import serializers

from apps.catalog.models import StoreCategory


class StoreCategorySerializer(serializers.ModelSerializer):
    """دستهٔ شخصی فروشگاه (فهرست تخت). بدون اطلاعات فروشگاه.

    ویو باید `depths` (دیکشنری شناسه ⇒ عمق) را در context بدهد و
    queryset باید از selector بیاید تا `product_count` داشته باشد.
    """

    parent_id = serializers.IntegerField(read_only=True)
    depth = serializers.SerializerMethodField()
    product_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = StoreCategory
        fields = [
            "id", "name", "parent_id", "depth", "sort_order", "is_active",
            "product_count", "created_at", "updated_at",
        ]
        read_only_fields = fields

    def get_depth(self, obj):
        return self.context["depths"][obj.pk]