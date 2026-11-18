from __future__ import annotations

from typing import Any

from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.http import HttpRequest

from .identifiers import normalize_email, normalize_phone_number


class IdentifierBackend(ModelBackend):
    """ورود با موبایل یا ایمیل. اگر شناسه @ داشت ایمیل است، وگرنه موبایل."""

    def authenticate(
        self,
        request: HttpRequest | None,
        username: str | None = None,
        password: str | None = None,
        **kwargs: Any,
    ):
        user_model = get_user_model()
        identifier = (
            username if username is not None else kwargs.get(user_model.USERNAME_FIELD)
        )
        if not isinstance(identifier, str) or password is None:
            return None

        user = self._find_user(identifier.strip())
        if user is None:
            # زمان پاسخ را برابر نگه می‌داریم تا نتوان فهمید شناسه وجود دارد یا نه
            user_model().set_password(password)
            return None

        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None

    @staticmethod
    def _find_user(identifier: str):
        user_model = get_user_model()
        if not identifier:
            return None
        if "@" in identifier:
            lookup = {"email": normalize_email(identifier)}
        else:
            lookup = {"phone_number": normalize_phone_number(identifier)}
        return user_model.objects.filter(**lookup).first()