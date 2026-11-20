from rest_framework import serializers

from apps.catalog.models import CategoryAttribute


class CategoryAttributeCreateSerializer(serializers.Serializer):
    attribute_id = serializers.IntegerField()
    role = serializers.CharField(required=False)
    is_required = serializers.BooleanField(required=False)
    is_filterable = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)


class CategoryAttributeUpdateSerializer(serializers.Serializer):
    role = serializers.CharField(required=False)
    is_required = serializers.BooleanField(required=False)
    is_filterable = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    is_active = serializers.BooleanField(required=False)


class CategoryAttributeSerializer(serializers.ModelSerializer):
    category_id = serializers.IntegerField(read_only=True)
    attribute = serializers.SerializerMethodField()

    class Meta:
        model = CategoryAttribute
        fields = [
            "id",
            "category_id",
            "attribute",
            "role",
            "is_required",
            "is_filterable",
            "sort_order",
            "is_active",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_attribute(self, obj):
        attribute = obj.attribute
        return {
            "id": attribute.pk,
            "code": attribute.code,
            "name": attribute.name,
            "value_type": attribute.value_type,
            "is_active": attribute.is_active,
            "unit_code": attribute.unit.code if attribute.unit else None,
        }


class EffectiveCategoryAttributeSerializer(CategoryAttributeSerializer):
    """نیاز به context={"category_id": ...} دارد تا ردیف‌های ارثی مشخص شوند."""

    inherited = serializers.SerializerMethodField()
    source_category_slug = serializers.SerializerMethodField()

    class Meta(CategoryAttributeSerializer.Meta):
        fields = [
            *CategoryAttributeSerializer.Meta.fields,
            "inherited",
            "source_category_slug",
        ]
        read_only_fields = fields

    def get_inherited(self, obj):
        return obj.category_id != self.context["category_id"]

    def get_source_category_slug(self, obj):
        return obj.category.slug