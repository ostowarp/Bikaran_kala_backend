from rest_framework import serializers

from apps.catalog.models import CatalogProduct, ProductVariant, StoreProduct
from apps.catalog.products.serializers import (
    OptionValueSerializer,
    SpecValueSerializer,
    VariantSerializer,
)


class StoreProductProductSerializer(serializers.ModelSerializer):
    """اطلاعات پایهٔ کالای مشترک. بدون وضعیت و بدون سازنده."""

    brand_name = serializers.CharField(
        source="brand.name", read_only=True, allow_null=True
    )
    category_name = serializers.CharField(
        source="category.name", read_only=True, allow_null=True
    )
    unit_name = serializers.CharField(
        source="unit.name", read_only=True, allow_null=True
    )

    class Meta:
        model = CatalogProduct
        fields = [
            "id", "name", "brand", "brand_name", "category", "category_name",
            "unit", "unit_name",
        ]
        read_only_fields = fields


class StoreProductSerializer(serializers.ModelSerializer):
    """کالای فروشگاه: فقط داده‌های همین فروشگاه. بدون created_by."""

    variant = VariantSerializer(read_only=True)
    product = StoreProductProductSerializer(source="variant.product", read_only=True)

    class Meta:
        model = StoreProduct
        fields = [
            "id", "sku", "is_active", "created_at", "updated_at",
            "variant", "product",
        ]
        read_only_fields = fields


class LookupVariantSerializer(serializers.ModelSerializer):
    """واریانت در نتیجهٔ جستجوی کل پلتفرم؛ با already_added برای همین فروشگاه.

    ویو باید `added_ids` (مجموعهٔ شناسهٔ واریانت‌های اضافه‌شده) را در context بدهد.
    """

    option_values = OptionValueSerializer(many=True, read_only=True)
    already_added = serializers.SerializerMethodField()

    class Meta:
        model = ProductVariant
        fields = ["id", "name", "is_default", "option_values", "already_added"]
        read_only_fields = fields

    def get_already_added(self, obj):
        return obj.pk in self.context["added_ids"]


class LookupProductSerializer(StoreProductProductSerializer):
    """فقط اطلاعات پایه برای فروشندهٔ دیگر: بدون id کالا، بدون وضعیت و سازنده.

    ویو باید `variants` (فهرست واریانت‌های قابل‌نمایش) و `added_ids` را
    در context بدهد.
    """

    variants = serializers.SerializerMethodField()
    spec_values = SpecValueSerializer(many=True, read_only=True)

    class Meta(StoreProductProductSerializer.Meta):
        fields = [
            name for name in StoreProductProductSerializer.Meta.fields if name != "id"
        ] + ["description", "spec_values", "variants"]
        read_only_fields = fields

    def get_variants(self, obj):
        return LookupVariantSerializer(
            self.context["variants"], many=True, context=self.context
        ).data