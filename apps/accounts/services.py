from django.contrib.auth import authenticate
from django.contrib.auth.models import update_last_login
from django.db import IntegrityError, transaction
from rest_framework.exceptions import AuthenticationFailed, ValidationError
from rest_framework.request import Request
from rest_framework_simplejwt.tokens import RefreshToken

from .models import User


def issue_tokens(user: User) -> dict[str, str]:
    """برای کاربر یک جفت توکن (access و refresh) می‌سازد."""
    refresh = RefreshToken.for_user(user)
    return {"access": str(refresh.access_token), "refresh": str(refresh)}


def register_customer(
    *,
    phone_number: str | None = None,
    email: str | None = None,
    password: str,
    first_name: str = "",
    last_name: str = "",
) -> User:
    """کاربر عادی (مشتری) می‌سازد. هیچ دسترسی ویژه‌ای ندارد."""
    try:
        with transaction.atomic():
            return User.objects.create_user(
                phone_number=phone_number,
                email=email,
                password=password,
                first_name=first_name,
                last_name=last_name,
            )
    except IntegrityError:
        # دو ثبت‌نام هم‌زمان با یک شماره: Serializer هر دو را معتبر دیده،
        # ولی قید یکتایی دیتابیس دومی را رد کرده است.
        raise ValidationError(
            {"non_field_errors": ["این شماره موبایل یا ایمیل قبلاً ثبت شده است."]}
        )


def authenticate_user(request: Request, identifier: str, password: str) -> User:
    """کاربر را با موبایل یا ایمیل و رمز احراز هویت می‌کند."""
    user = authenticate(request=request, username=identifier, password=password)
    if user is None:
        # پیام عمداً یکسان است: نمی‌گوییم شناسه وجود ندارد یا رمز غلط است
        raise AuthenticationFailed("شناسه یا رمز عبور اشتباه است.")
    update_last_login(None, user)
    return user