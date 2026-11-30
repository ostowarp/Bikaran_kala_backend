from rest_framework import serializers

from apps.catalog.models import (
    Barcode,
    CatalogProduct,
    ProductImage,
    ProductSpecValue,
    ProductVariant,
    VariantBarcode,
    VariantOptionValue,
)


class OptionValueSerializer(serializers.ModelSerializer):
    attribute_name = serializers.CharField(source="attribute.name", read_only=True)
    option_label = serializers.CharField(source="option.label", read_only=True)
    color_code = serializers.CharField(
        source="option.color_code", read_only=True, allow_null=True
    )

    class Meta:
        model = VariantOptionValue
        fields = [
            "attribute", "attribute_name", "option", "option_label", "color_code",
        ]
        read_only_fields = fields


class VariantBarcodeItemSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source="barcode_id", read_only=True)
    code = serializers.CharField(source="barcode.code", read_only=True)

    class Meta:
        model = VariantBarcode
        fields = ["id", "code", "is_primary"]
        read_only_fields = fields


class VariantSerializer(serializers.ModelSerializer):
    option_values = OptionValueSerializer(many=True, read_only=True)
    barcodes = VariantBarcodeItemSerializer(
        source="variant_barcodes", many=True, read_only=True
    )

    class Meta:
        model = ProductVariant
        fields = [
            "id", "name", "is_default", "is_active", "option_values", "barcodes",
            "weight_grams", "length_mm", "width_mm", "height_mm",
        ]
        read_only_fields = fields


class SpecValueSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProductSpecValue
        fields = ["attribute", "option", "value_number", "value_boolean", "value_text"]
        read_only_fields = fields


class BarcodeSerializer(serializers.ModelSerializer):
    class Meta:
        model = Barcode
        fields = ["id", "code"]
        read_only_fields = fields


class ProductImageSerializer(serializers.ModelSerializer):
    variant_id = serializers.IntegerField(read_only=True, allow_null=True)

    class Meta:
        model = ProductImage
        fields = ["id", "variant_id", "image", "is_main", "sort_order"]
        read_only_fields = fields


class ProductSerializer(serializers.ModelSerializer):
    brand_name = serializers.CharField(
        source="brand.name", read_only=True, allow_null=True
    )
    category_name = serializers.CharField(
        source="category.name", read_only=True, allow_null=True
    )
    unit_name = serializers.CharField(
        source="unit.name", read_only=True, allow_null=True
    )
    created_by_store_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = CatalogProduct
        fields = [
            "id", "name", "english_name", "brand", "brand_name", "category", "category_name",
            "unit", "unit_name", "description", "is_active", "status",
            "created_by_store_id", "created_at", "updated_at",
        ]
        read_only_fields = fields


class ProductDetailSerializer(ProductSerializer):
    variants = VariantSerializer(many=True, read_only=True)
    spec_values = SpecValueSerializer(many=True, read_only=True)
    barcodes = BarcodeSerializer(many=True, read_only=True)
    images = ProductImageSerializer(many=True, read_only=True)

    class Meta(ProductSerializer.Meta):
        fields = ProductSerializer.Meta.fields + [
            "variants", "spec_values", "barcodes", "images",
        ]
        read_only_fields = fields