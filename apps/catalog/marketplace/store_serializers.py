from rest_framework import serializers


class MarketplaceStoreCategorySerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class MarketplaceStoreCardSerializer(serializers.Serializer):
    """فهرست مجاز صریح: آدرس و تلفن فروشگاه هرگز اینجا نیست."""

    name = serializers.CharField(read_only=True)
    slug = serializers.CharField(read_only=True)
    logo = serializers.ImageField(read_only=True, allow_null=True)
    description = serializers.CharField(read_only=True)
    business_category = MarketplaceStoreCategorySerializer(
        read_only=True, allow_null=True
    )
    product_count = serializers.IntegerField(read_only=True)

class MarketplaceStoreFilterOptionSerializer(serializers.Serializer):
    """فهرست مجاز صریح برای یک گزینهٔ فیلتر."""

    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    store_count = serializers.IntegerField(read_only=True)
