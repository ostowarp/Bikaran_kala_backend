from __future__ import annotations

from typing import TYPE_CHECKING, Any

from django.contrib.auth.models import BaseUserManager

from .identifiers import normalize_email, normalize_phone_number

if TYPE_CHECKING:
    from .models import User


class UserManager(BaseUserManager):
    """منیجر کاربر: به‌جای username با موبایل یا ایمیل کار می‌کند."""

    def _create_user(
        self,
        phone_number: str | None,
        email: str | None,
        password: str | None,
        **extra_fields: Any,
    ) -> User:
        phone = normalize_phone_number(phone_number) if phone_number else None
        mail = normalize_email(email) if email else None
        if not phone and not mail:
            raise ValueError("حداقل یکی از شماره موبایل یا ایمیل الزامی است.")

        user = self.model(phone_number=phone, email=mail, **extra_fields)
        user.set_password(password)  # رمز به‌صورت هش ذخیره می‌شود
        user.save(using=self._db)
        return user

    def create_user(
        self,
        phone_number: str | None = None,
        email: str | None = None,
        password: str | None = None,
        **extra_fields: Any,
    ) -> User:
        extra_fields.setdefault("is_staff", False)
        extra_fields.setdefault("is_superuser", False)
        return self._create_user(phone_number, email, password, **extra_fields)

    def create_superuser(
        self,
        phone_number: str | None = None,
        email: str | None = None,
        password: str | None = None,
        **extra_fields: Any,
    ) -> User:
        # ابرکاربر باید موبایل داشته باشد چون شناسه ورود به پنل ادمین موبایل است
        if not phone_number:
            raise ValueError("ابرکاربر باید شماره موبایل داشته باشد.")
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self._create_user(phone_number, email, password, **extra_fields)