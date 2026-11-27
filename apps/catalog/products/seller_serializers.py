from rest_framework import serializers

from apps.catalog.models import CatalogProduct

from .serializers import (
    BarcodeSerializer,
    ProductImageSerializer,
    ProductSerializer,
    SpecValueSerializer,
    VariantSerializer,
)

# فروشنده فقط کالای پیش‌نویس یا ردشدهٔ خودش را می‌تواند ویرایش کند.
EDITABLE_STATUSES = (
    CatalogProduct.Status.DRAFT,
    CatalogProduct.Status.REJECTED,
)

_SELLER_FIELDS = [
    name for name in ProductSerializer.Meta.fields if name != "created_by_store_id"
] + ["is_mine", "can_edit"]


class SellerProductSerializer(ProductSerializer):
    """خروجی کالا برای فروشنده: بدون created_by_store_id، با is_mine و can_edit.

    ویو باید این دو کلید را در context بدهد:
    - store: فروشگاه فعلی
    - can_update: آیا کاربر مجوز products.product.update دارد؟
    """

    is_mine = serializers.SerializerMethodField()
    can_edit = serializers.SerializerMethodField()

    class Meta(ProductSerializer.Meta):
        fields = _SELLER_FIELDS
        read_only_fields = fields

    def _store_id(self):
        return self.context["store"].pk

    def get_is_mine(self, obj):
        return obj.created_by_store_id == self._store_id()

    def get_can_edit(self, obj):
        # سه شرط با هم: مجوز update، مال همین فروشگاه، وضعیت قابل‌ویرایش.
        if not self.context.get("can_update", False):
            return False
        return self.get_is_mine(obj) and obj.status in EDITABLE_STATUSES


class SellerProductDetailSerializer(SellerProductSerializer):
    variants = VariantSerializer(many=True, read_only=True)
    spec_values = SpecValueSerializer(many=True, read_only=True)
    barcodes = BarcodeSerializer(many=True, read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)

    class Meta(SellerProductSerializer.Meta):
        fields = SellerProductSerializer.Meta.fields + [
            "variants",
            "spec_values",
            "barcodes",
            "images",
        ]
        read_only_fields = fields