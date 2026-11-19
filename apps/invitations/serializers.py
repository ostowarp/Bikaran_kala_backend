from rest_framework import serializers

from .models import Invitation, InvitationStatus
from .services import is_expired


class InvitationSerializer(serializers.ModelSerializer):
    role_id = serializers.IntegerField(read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)
    is_expired = serializers.SerializerMethodField()

    class Meta:
        model = Invitation
        fields = [
            "id",
            "phone_number",
            "role_id",
            "role_name",
            "status",
            "expires_at",
            "is_expired",
            "invited_by",
            "accepted_at",
            "created_at",
        ]
        read_only_fields = fields

    def get_is_expired(self, obj) -> bool:
        return obj.status == InvitationStatus.PENDING and is_expired(obj)


class InvitationCreatedSerializer(InvitationSerializer):
    """پاسخ ساخت دعوت: شامل token که فقط همین یک بار نشان داده می‌شود."""

    token = serializers.CharField(read_only=True)

    class Meta(InvitationSerializer.Meta):
        fields = InvitationSerializer.Meta.fields + ["token"]
        read_only_fields = fields


class InvitationCreateSerializer(serializers.Serializer):
    phone_number = serializers.CharField(max_length=20)
    role_id = serializers.IntegerField()


class AcceptInvitationSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)


class AcceptNewUserSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=200)
    first_name = serializers.CharField(max_length=150)
    last_name = serializers.CharField(max_length=150)
    password = serializers.CharField(
        max_length=128, write_only=True, trim_whitespace=False
    )


class AcceptResultSerializer(serializers.Serializer):
    """شکل پاسخ قبول دعوت (برای مستندات Swagger)."""

    membership_id = serializers.IntegerField()
    store_id = serializers.IntegerField()
    store_name = serializers.CharField()
    role_id = serializers.IntegerField()
    role_name = serializers.CharField()

def mask_phone(phone):
    """0912***4567: نیمهٔ شماره پنهان می‌شود."""
    return f"{phone[:4]}***{phone[-4:]}"


class InvitationPreviewSerializer(serializers.Serializer):
    """شکل پاسخ پیش‌نمایش (فقط خواندنی)."""

    store_name = serializers.CharField()
    role_name = serializers.CharField()
    phone_masked = serializers.CharField()
    expires_at = serializers.DateTimeField()
    has_account = serializers.BooleanField()