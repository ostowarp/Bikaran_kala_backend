from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.sellers.models import Seller, SellerLegalInfo, SellerStatus
from apps.sellers.profile.serializers import SellerLegalInfoSerializer, _has_legal_info


class AdminSellerListSerializer(serializers.ModelSerializer):
    """فهرست ادمین: بدون اطلاعات حساس (کد ملی و شبا)."""

    owner_id = serializers.IntegerField(read_only=True)
    owner_name = serializers.SerializerMethodField()
    has_legal_info = serializers.SerializerMethodField()

    class Meta:
        model = Seller
        fields = [
            "id",
            "owner_id",
            "owner_name",
            "seller_type",
            "name",
            "phone_number",
            "status",
            "status_reason",
            "has_legal_info",
            "created_at",
            "updated_at",
        ]
        read_only_fields = fields

    def get_owner_name(self, obj) -> str:
        return f"{obj.owner.first_name} {obj.owner.last_name}".strip()

    def get_has_legal_info(self, obj) -> bool:
        return _has_legal_info(obj)


class AdminSellerDetailSerializer(AdminSellerListSerializer):
    """جزئیات ادمین: همراه با اطلاعات حقوقی برای بررسی."""

    legal_info = serializers.SerializerMethodField()

    class Meta(AdminSellerListSerializer.Meta):
        fields = AdminSellerListSerializer.Meta.fields + ["legal_info"]
        read_only_fields = fields

    @extend_schema_field(SellerLegalInfoSerializer(allow_null=True))
    def get_legal_info(self, obj):
        try:
            info = obj.legal_info
        except SellerLegalInfo.DoesNotExist:
            return None
        return SellerLegalInfoSerializer(info).data


class AdminSellerStatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(
        choices=[
            SellerStatus.ACTIVE,
            SellerStatus.REJECTED,
            SellerStatus.SUSPENDED,
        ]
    )
    reason = serializers.CharField(
        max_length=1000, required=False, allow_blank=True, default=""
    )