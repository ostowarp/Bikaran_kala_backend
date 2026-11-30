from rest_framework import serializers

from apps.catalog.products.serializers import (
    OptionValueSerializer,
    ProductImageSerializer,
    SpecValueSerializer,
)

from .pricing import format_rial


class PublicNameSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)


class PublicBrandSerializer(PublicNameSerializer):
    logo = serializers.ImageField(read_only=True, allow_null=True)


class PublicOfferSerializer(serializers.Serializer):
    store = PublicNameSerializer(read_only=True)
    price_rial = serializers.CharField(read_only=True)
    price_before_discount_rial = serializers.CharField(read_only=True, allow_null=True)
    discount_percent = serializers.IntegerField(read_only=True, allow_null=True)
    discount_ends_at = serializers.DateTimeField(read_only=True, allow_null=True)


class PublicVariantSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    is_default = serializers.BooleanField(read_only=True)
    option_values = OptionValueSerializer(many=True, read_only=True)
    offers = PublicOfferSerializer(source="public_offers", many=True, read_only=True)


class MarketplaceProductCardSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    english_name = serializers.CharField(read_only=True)
    brand = PublicBrandSerializer(read_only=True, allow_null=True)
    category = PublicNameSerializer(read_only=True, allow_null=True)
    main_image = serializers.SerializerMethodField()
    store_count = serializers.IntegerField(read_only=True)
    min_price_rial = serializers.SerializerMethodField()
    price_before_discount_rial = serializers.SerializerMethodField()
    discount_percent = serializers.SerializerMethodField()
    discount_ends_at = serializers.DateTimeField(read_only=True, allow_null=True)

    def get_main_image(self, obj):
        for photo in obj.public_images:
            if photo.is_main and photo.image:
                return photo.image.url
        return None

    def get_min_price_rial(self, obj):
        value = getattr(obj, "min_price", None)
        return None if value is None else format_rial(value)

    def get_price_before_discount_rial(self, obj):
        value = getattr(obj, "price_before_discount", None)
        if value is None or not getattr(obj, "discount_percent", None):
            return None
        return format_rial(value)

    def get_discount_percent(self, obj):
        return getattr(obj, "discount_percent", None) or None


class MarketplaceProductDetailSerializer(MarketplaceProductCardSerializer):
    description = serializers.CharField(read_only=True)
    spec_values = SpecValueSerializer(many=True, read_only=True)
    images = ProductImageSerializer(source="public_images", many=True, read_only=True)
    variants = PublicVariantSerializer(
        source="public_variants", many=True, read_only=True
    )


class BrandFilterOptionSerializer(PublicBrandSerializer):
    product_count = serializers.IntegerField(read_only=True)


class AttributeOptionFilterSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    color_code = serializers.CharField()
    product_count = serializers.IntegerField()


class AttributeFilterOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    value_type = serializers.CharField()
    options = AttributeOptionFilterSerializer(many=True)
