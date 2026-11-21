from rest_framework import serializers

from apps.catalog.models import Attribute, AttributeOption, Unit


# ---------- واحد ----------

class UnitSerializer(serializers.ModelSerializer):
    class Meta:
        model = Unit
        fields = ["id", "code", "name", "symbol", "allows_decimal", "sort_order", "is_active"]
        read_only_fields = fields


class UnitCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=100)
    symbol = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")
    allows_decimal = serializers.BooleanField(required=False, default=True)
    sort_order = serializers.IntegerField(min_value=0, required=False, default=0)


class UnitUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    symbol = serializers.CharField(max_length=20, required=False, allow_blank=True)
    allows_decimal = serializers.BooleanField(required=False)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    is_active = serializers.BooleanField(required=False)


# ---------- ویژگی ----------

class AttributeSerializer(serializers.ModelSerializer):
    unit_code = serializers.SerializerMethodField()
    options_count = serializers.SerializerMethodField()

    class Meta:
        model = Attribute
        fields = [
            "id", "code", "name", "value_type", "unit", "unit_code",
            "help_text", "sort_order", "is_active", "options_count",
        ]
        read_only_fields = fields

    def get_unit_code(self, obj):
        return obj.unit.code if obj.unit_id else None

    def get_options_count(self, obj):
        value = getattr(obj, "options_count", None)
        return value if value is not None else obj.options.count()


class AttributeCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=50)
    name = serializers.CharField(max_length=100)
    value_type = serializers.ChoiceField(choices=Attribute.ValueType.choices)
    unit_id = serializers.IntegerField(required=False, allow_null=True, default=None)
    help_text = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")
    sort_order = serializers.IntegerField(min_value=0, required=False, default=0)


class AttributeUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    unit_id = serializers.IntegerField(required=False, allow_null=True)
    help_text = serializers.CharField(max_length=255, required=False, allow_blank=True)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    is_active = serializers.BooleanField(required=False)


# ---------- گزینه ----------

class OptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = AttributeOption
        fields = ["id", "attribute", "label", "value", "color_code", "sort_order", "is_active"]
        read_only_fields = fields


class OptionCreateSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=100)
    value = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    color_code = serializers.CharField(max_length=7, required=False, allow_blank=True, default="")
    sort_order = serializers.IntegerField(min_value=0, required=False, default=0)


class OptionUpdateSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=100, required=False)
    color_code = serializers.CharField(max_length=7, required=False, allow_blank=True)
    sort_order = serializers.IntegerField(min_value=0, required=False)
    is_active = serializers.BooleanField(required=False)