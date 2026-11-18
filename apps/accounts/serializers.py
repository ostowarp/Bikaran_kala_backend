from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from .identifiers import normalize_email, normalize_phone_number, phone_number_validator
from .models import User


class UserSerializer(serializers.ModelSerializer):
    """اطلاعات عمومی پروفایل. فقط نام و نام خانوادگی قابل ویرایش است."""

    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id",
            "phone_number",
            "email",
            "first_name",
            "last_name",
            "full_name",
            "date_joined",
        ]
        read_only_fields = ["id", "phone_number", "email", "date_joined"]


class RegisterSerializer(serializers.Serializer):
    phone_number = serializers.CharField(required=False, allow_blank=True, max_length=20)
    email = serializers.EmailField(required=False, allow_blank=True)
    password = serializers.CharField(write_only=True, trim_whitespace=False)
    first_name = serializers.CharField(required=False, allow_blank=True, max_length=150)
    last_name = serializers.CharField(required=False, allow_blank=True, max_length=150)

    def validate_phone_number(self, value: str) -> str | None:
        if not value:
            return None
        phone = normalize_phone_number(value)
        try:
            phone_number_validator(phone)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(exc.messages)
        if User.objects.filter(phone_number=phone).exists():
            raise serializers.ValidationError("این شماره موبایل قبلاً ثبت شده است.")
        return phone

    def validate_email(self, value: str) -> str | None:
        if not value:
            return None
        mail = normalize_email(value)
        if User.objects.filter(email=mail).exists():
            raise serializers.ValidationError("این ایمیل قبلاً ثبت شده است.")
        return mail

    def validate(self, attrs: dict) -> dict:
        if not attrs.get("phone_number") and not attrs.get("email"):
            raise serializers.ValidationError(
                "حداقل یکی از شماره موبایل یا ایمیل الزامی است."
            )
        # کاربر موقت (ذخیره نمی‌شود) تا بررسی شباهت رمز به اطلاعات کاربر انجام شود
        candidate = User(
            phone_number=attrs.get("phone_number"),
            email=attrs.get("email"),
            first_name=attrs.get("first_name", ""),
            last_name=attrs.get("last_name", ""),
        )
        try:
            validate_password(attrs["password"], user=candidate)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"password": list(exc.messages)})
        return attrs


class LoginSerializer(serializers.Serializer):
    identifier = serializers.CharField(max_length=150, help_text="موبایل یا ایمیل")
    password = serializers.CharField(write_only=True, trim_whitespace=False)


class RefreshInputSerializer(serializers.Serializer):
    refresh = serializers.CharField()


class AuthResponseSerializer(serializers.Serializer):
    """فقط برای نمایش شکل پاسخ در Swagger."""

    user = UserSerializer()
    access = serializers.CharField()
    refresh = serializers.CharField()