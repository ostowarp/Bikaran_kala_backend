from rest_framework import serializers


class FormOptionSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    label = serializers.CharField(read_only=True)
    color_code = serializers.CharField(read_only=True)


class FormAttributeSerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)
    value_type = serializers.CharField(read_only=True)
    unit_name = serializers.SerializerMethodField()
    help_text = serializers.CharField(read_only=True)

    def get_unit_name(self, obj):
        return obj.unit.name if obj.unit else None


class FormRowSerializer(serializers.Serializer):
    attribute = FormAttributeSerializer(read_only=True)
    is_required = serializers.BooleanField(read_only=True)
    options = FormOptionSerializer(many=True, read_only=True)


class FormCategorySerializer(serializers.Serializer):
    id = serializers.IntegerField(read_only=True)
    name = serializers.CharField(read_only=True)


class CategoryFormSerializer(serializers.Serializer):
    category = FormCategorySerializer(read_only=True)
    specs = FormRowSerializer(many=True, read_only=True)
    variants = FormRowSerializer(many=True, read_only=True)