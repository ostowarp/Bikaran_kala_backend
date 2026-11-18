from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from .identifiers import normalize_email, normalize_phone_number, phone_number_validator
from .managers import UserManager


class User(AbstractBaseUser, PermissionsMixin):
    """هویت کاربر. نقش‌ها اینجا نیستند و در اپ access تعریف می‌شوند."""
    # null=True عمدی است: چند کاربر بدون موبایل (یا بدون ایمیل) باید بتوانند وجود داشته باشند
    phone_number = models.CharField(
        'phone number',
        max_length=11,
        unique=True,
        null=True,
        blank=True,
        validators=[phone_number_validator],
    )
    email = models.EmailField('email' , unique=True , null=True,blank=True)
    first_name = models.CharField('first_name' , max_length=150 , blank=True)
    last_name = models.CharField('last_name' , max_length=150 , blank=True)


    is_active = models.BooleanField('active' , default=True)
    is_staff = models.BooleanField('access to admin django' , default=False)
    date_joined = models.DateTimeField('joined_date' , default=timezone.now)

    # برای OTP و تأیید ایمیل در نسخه‌های بعد. الان فقط ستون را می‌سازیم
    # تا بعداً migration پرخطر لازم نشود.
    phone_verified_at = models.DateTimeField("زمان تأیید موبایل", null=True, blank=True)
    email_verified_at = models.DateTimeField("زمان تأیید ایمیل", null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "phone_number"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS: list[str] = []


    class Meta:
        verbose_name = "user"
        verbose_name_plural = "users"
        ordering = ["-date_joined"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(phone_number__isnull=False)
                | models.Q(email__isnull=False),
                name="user_requires_phone_or_email",
                violation_error_message="add email or phone number.",
            ),
        ]

    def _normalize_identifiers(self) -> None:
        """مقدار خالی را None و قالب‌ها را استاندارد می‌کند."""
        self.phone_number = (
            normalize_phone_number(self.phone_number) if self.phone_number else None
        )
        self.email = normalize_email(self.email) if self.email else None

    def clean(self) -> None:
        super().clean()
        self._normalize_identifiers()
        if not self.phone_number and not self.email:
            raise ValidationError("add email or phone number.")

    def save(self, *args, **kwargs) -> None:
        self._normalize_identifiers()
        super().save(*args, **kwargs)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    def __str__(self) -> str:
        return self.phone_number or self.email or f"user-{self.pk}"