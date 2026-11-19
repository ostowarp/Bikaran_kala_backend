from django.core.exceptions import ValidationError as DjangoValidationError
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.accounts.identifiers import normalize_phone_number, phone_number_validator

from .models import Seller, SellerLegalInfo, SellerStatus, SellerType


def _has_legal_info(seller) -> bool:
    try:
        seller.legal_info
        return True
    except SellerLegalInfo.DoesNotExist:
        return False


class SellerRegisterSerializer(serializers.Serializer):
    seller_type = serializers.ChoiceField(choices=SellerType.choices)
    name = serializers.CharField(max_length=150)
    phone_number = serializers.CharField(max_length=20)

    def validate_phone_number(self, value):
        phone = normalize_phone_number(value)
        try:
            if not phone:
                raise DjangoValidationError("invalid")
            phone_number_validator(phone)
        except DjangoValidationError:
            raise serializers.ValidationError("شماره موبایل معتبر نیست. نمونه: 09121234567")
        return phone


class SellerSerializer(serializers.ModelSerializer):
    has_legal_info = serializers.SerializerMethodField()

    class Meta:
        model = Seller
        fields = [
            "id",
            "seller_type",
            "name",
            "phone_number",
            "status",
            "status_reason",
            "has_legal_info",
            "created_at",
        ]
        read_only_fields = fields

    def get_has_legal_info(self, obj) -> bool:
        return _has_legal_info(obj)


class SellerLegalInfoInputSerializer(serializers.Serializer):
    national_id = serializers.CharField(max_length=20)
    sheba = serializers.CharField(max_length=40)
    account_holder_name = serializers.CharField(max_length=150)
    company_name = serializers.CharField(
        max_length=150, required=False, allow_blank=True, default=""
    )
    company_national_id = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )
    registration_number = serializers.CharField(
        max_length=30, required=False, allow_blank=True, default=""
    )
    economic_code = serializers.CharField(
        max_length=20, required=False, allow_blank=True, default=""
    )


class SellerLegalInfoSerializer(serializers.ModelSerializer):
    class Meta:
        model = SellerLegalInfo
        fields = [
            "national_id",
            "sheba",
            "account_holder_name",
            "company_name",
            "company_national_id",
            "registration_number",
            "economic_code",
            "updated_at",
        ]
        read_only_fields = fields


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