from rest_framework import serializers

from apps.catalog.models import Brand, CatalogProduct, Category, Unit


class StrictSerializer(serializers.Serializer):
    """فیلد ناشناخته را رد می‌کند، به‌جای اینکه نادیده بگیرد."""

    def to_internal_value(self, data):
        if hasattr(data, "keys"):
            unknown = set(data) - set(self.fields)
            if unknown:
                raise serializers.ValidationError(
                    {name: "این فیلد شناخته‌شده نیست." for name in sorted(unknown)}
                )
        return super().to_internal_value(data)


def _relation(model, **kwargs):
    return serializers.PrimaryKeyRelatedField(
        queryset=model.objects.all(), allow_null=True, **kwargs
    )


class ProductCreateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=255)
    english_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True, default=""
    )
    brand = _relation(Brand, required=False, default=None)
    category = _relation(Category, required=False, default=None)
    unit = _relation(Unit, required=False, default=None)
    description = serializers.CharField(
        max_length=5000, required=False, allow_blank=True, default=""
    )
    status = serializers.ChoiceField(
        choices=[CatalogProduct.Status.DRAFT, CatalogProduct.Status.APPROVED],
        required=False,
        default=CatalogProduct.Status.DRAFT,
    )


class ProductUpdateSerializer(StrictSerializer):
    name = serializers.CharField(max_length=255, required=False)
    english_name = serializers.CharField(
        max_length=255, required=False, allow_blank=True
    )
    brand = _relation(Brand, required=False)
    category = _relation(Category, required=False)
    unit = _relation(Unit, required=False)
    description = serializers.CharField(
        max_length=5000, required=False, allow_blank=True
    )
    is_active = serializers.BooleanField(required=False)