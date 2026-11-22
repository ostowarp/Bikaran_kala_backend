from rest_framework import serializers

from apps.access.models import Role

ROLE_NAME_MAX_LENGTH = Role._meta.get_field("name").max_length



# ---------- نقش‌ها ----------

class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["id", "name", "is_system", "permissions"]
        read_only_fields = fields

    def get_permissions(self, obj):
        # از prefetch استفاده می‌کند و کوئری اضافه نمی‌زند
        return sorted(p.code for p in obj.permissions.all())




class RoleCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=ROLE_NAME_MAX_LENGTH)
    permission_codes = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=False,
    )


class RoleUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=ROLE_NAME_MAX_LENGTH, required=False)
    permission_codes = serializers.ListField(
        child=serializers.CharField(),
        allow_empty=False,
        required=False,
    )

    def validate(self, attrs):
        if not attrs:
            raise serializers.ValidationError(
                "حداقل یکی از فیلدهای name یا permission_codes را بفرستید."
            )
        return attrs


