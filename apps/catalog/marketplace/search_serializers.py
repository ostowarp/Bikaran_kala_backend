from rest_framework import serializers


class MarketplaceSearchCategorySerializer(serializers.Serializer):
    """پیشنهاد دسته در جستجو. فهرست مجاز صریح."""

    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    product_count = serializers.IntegerField(read_only=True)
