from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from apps.accounts.identifiers import normalize_phone_number, phone_number_validator
from apps.catalog.products.input_serializers import StrictSerializer

from apps.stores.models import BusinessCategory, Store
from .address_rules import AddressValidationMixin
from django.utils.text import slugify


class StoreSerializer(serializers.ModelSerializer):
    logo = serializers.SerializerMethodField()
    business_category = serializers.SerializerMethodField()

    def get_logo(self, obj):
        """آدرس لوگو (مثل /media/stores/logos/x.png) یا None اگر لوگو ندارد."""
        return obj.logo.url if obj.logo else None

    def get_business_category(self, obj):
        """نوع کسب‌وکار به شکل {id, name} یا None."""
        category = obj.business_category
        if category is None:
            return None
        return {"id": category.id, "name": category.name}
    class Meta:
        model = Store
        fields = [
            "id",
            "name",
            "slug",
            "phone_number",
            "address",
            "province",
            "city",
            "postal_code",
            "logo",
            "description",
            "business_category",
            "status",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "slug", "status", "created_at", "updated_at"]


class StoreCreateSerializer(AddressValidationMixin, serializers.Serializer):
    name = serializers.CharField(max_length=150)
    slug = serializers.CharField(max_length=150, required=False, allow_blank=True)
    phone_number = serializers.CharField(max_length=20)
    address = serializers.CharField(required=False, allow_blank=True)
    province = serializers.CharField(max_length=100, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    postal_code = serializers.CharField(max_length=20, required=False, allow_blank=True)

    def validate_phone_number(self, value):
        phone = normalize_phone_number(value)
        try:
            if not phone:
                raise DjangoValidationError("invalid")
            phone_number_validator(phone)
        except DjangoValidationError:
            raise serializers.ValidationError("شماره موبایل معتبر نیست. نمونه: 09121234567")
        return phone
    
    def validate_slug(self, value):
        if not value:
            return ""
        slug = slugify(value, allow_unicode=True)
        if not slug:
            raise serializers.ValidationError(
                "شناسه آدرس فقط می‌تواند شامل حروف، عدد و خط تیره باشد."
            )
        return slug



class StoreUpdateSerializer(AddressValidationMixin, StrictSerializer):
    name = serializers.CharField(max_length=150, required=False)
    phone_number = serializers.CharField(max_length=20, required=False)
    address = serializers.CharField(required=False, allow_blank=True)
    province = serializers.CharField(max_length=100, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    postal_code = serializers.CharField(max_length=20, required=False, allow_blank=True)
    description = serializers.CharField(
        max_length=1000, required=False, allow_blank=True
    )
    business_category_id = serializers.PrimaryKeyRelatedField(
        queryset=BusinessCategory.objects.filter(is_active=True),
        source="business_category",
        required=False,
        allow_null=True,
        error_messages={
            "does_not_exist": "نوع کسب‌وکار انتخاب‌شده وجود ندارد یا غیرفعال است.",
            "incorrect_type": "شناسهٔ نوع کسب‌وکار باید عدد باشد.",
        },
    )
    logo = serializers.FileField(
        required=False,
        error_messages={
            "invalid": "لوگو باید به صورت فایل ارسال شود.",
            "no_name": "فایل لوگو نام ندارد.",
            "empty": "فایل لوگو خالی است.",
        },
    )
    remove_logo = serializers.BooleanField(required=False)

    def validate_phone_number(self, value):
        if not value:
            return value
        phone = normalize_phone_number(value)
        try:
            phone_number_validator(phone)
        except DjangoValidationError:
            raise serializers.ValidationError("شماره موبایل معتبر نیست. نمونه: 09121234567")
        return phone

    def validate(self, attrs):
        if "logo" in attrs and attrs.get("remove_logo"):
            raise serializers.ValidationError(
                "همزمان نمی‌توان لوگو گذاشت و حذف کرد."
            )
        return attrs

