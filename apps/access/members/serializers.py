from rest_framework import serializers

from apps.access.models import StoreMembership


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


class MemberRoleChangeSerializer(serializers.Serializer):
    """ورودی تغییر نقش عضو. فیلد ناشناخته رد می‌شود."""

    role_id = serializers.IntegerField(min_value=1)

    def validate(self, attrs):
        unknown = set(self.initial_data) - set(self.fields)
        if unknown:
            raise serializers.ValidationError("فیلد غیرمجاز فرستاده شده است.")
        return attrs