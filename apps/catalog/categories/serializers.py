from rest_framework import serializers

from apps.catalog.models import Category


class CategoryWriteSerializer(serializers.Serializer):
    name = serializers.CharField()
    slug = serializers.CharField()
    parent_id = serializers.IntegerField(allow_null=True, required=False)
    icon = serializers.CharField(allow_blank=True, required=False)
    description = serializers.CharField(allow_blank=True, required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    seo_title = serializers.CharField(allow_blank=True, required=False)
    seo_description = serializers.CharField(allow_blank=True, required=False)
    seo_keywords = serializers.CharField(allow_blank=True, required=False)
    noindex = serializers.BooleanField(required=False)
    is_active = serializers.BooleanField(required=False)
    show_in_menu = serializers.BooleanField(required=False)
    is_featured = serializers.BooleanField(required=False)
    default_unit_id = serializers.IntegerField(allow_null=True, required=False)


class CategorySerializer(serializers.ModelSerializer):
    parent_id = serializers.IntegerField(read_only=True)
    default_unit_id = serializers.IntegerField(read_only=True)
    children_count = serializers.IntegerField(read_only=True)
    depth = serializers.SerializerMethodField()
    is_effectively_active = serializers.SerializerMethodField()

    class Meta:
        model = Category
        fields = [
            "id",
            "parent_id",
            "name",
            "slug",
            "icon",
            "description",
            "sort_order",
            "seo_title",
            "seo_description",
            "seo_keywords",
            "noindex",
            "is_active",
            "show_in_menu",
            "is_featured",
            "default_unit_id",
            "children_count",
            "depth",
            "is_effectively_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_depth(self, obj):
        depth = 1
        node = obj.parent
        while node is not None:
            depth += 1
            node = node.parent
        return depth

    def get_is_effectively_active(self, obj):
        node = obj
        while node is not None:
            if not node.is_active:
                return False
            node = node.parent
        return True