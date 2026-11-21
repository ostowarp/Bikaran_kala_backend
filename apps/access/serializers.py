"""
Serializerهای access: فقط شکل ورودی و خروجی.
قانون‌های اصلی (بالا کشیدن دسترسی، نام تکراری و...) در سرویس‌ها هستند.
"""
from rest_framework import serializers

from .models import Role, StoreMembership
from .registry.types import PLATFORM, STORE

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


# ---------- اعضا ----------

class MemberSerializer(serializers.ModelSerializer):
    user_id = serializers.IntegerField(read_only=True)
    first_name = serializers.CharField(source="user.first_name", read_only=True)
    last_name = serializers.CharField(source="user.last_name", read_only=True)
    phone_number = serializers.CharField(source="user.phone_number", read_only=True)
    role_id = serializers.IntegerField(read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)

    class Meta:
        model = StoreMembership
        fields = [
            "id",
            "user_id",
            "first_name",
            "last_name",
            "phone_number",
            "role_id",
            "role_name",
            "is_active",
            "created_at",
        ]
        read_only_fields = fields


# ---------- مجوزهای من ----------

class MyPermissionsSerializer(serializers.Serializer):
    permissions = serializers.ListField(child=serializers.CharField())


# ---------- فهرست مجوزها ----------

class CatalogQuerySerializer(serializers.Serializer):
    scope = serializers.ChoiceField(choices=[STORE, PLATFORM], default=STORE)


class CatalogPermissionSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()
    sensitive = serializers.BooleanField()


class CatalogModuleSerializer(serializers.Serializer):
    code = serializers.CharField()
    label = serializers.CharField()
    permissions = CatalogPermissionSerializer(many=True)