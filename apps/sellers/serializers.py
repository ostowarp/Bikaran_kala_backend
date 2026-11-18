from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.accounts.identifiers import normalize_phone_number, phone_number_validator

from .models import Seller, SellerType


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
    class Meta:
        model = Seller
        fields = ["id", "seller_type", "name", "phone_number", "status", "created_at"]
        read_only_fields = fields