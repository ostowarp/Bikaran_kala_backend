from django.conf import settings
from django.db import models
from django.db.models import Q


class Scope(models.TextChoices):
    STORE = "store", "فروشگاه"
    PLATFORM = "platform", "پلتفرم"


class Permission(models.Model):
    code = models.CharField("کد", max_length=100, unique=True)
    scope = models.CharField("حوزه", max_length=20, choices=Scope.choices)
    label = models.CharField("عنوان", max_length=150)

    class Meta:
        verbose_name = "مجوز"
        verbose_name_plural = "مجوزها"
        ordering = ["code"]

    def __str__(self):
        return self.code


class Role(models.Model):
    name = models.CharField("نام نقش", max_length=150)
    scope = models.CharField("حوزه", max_length=20, choices=Scope.choices)
    # store خالی = نقش آماده (برای همه‌ی فروشگاه‌ها)
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="roles",
        verbose_name="فروشگاه",
    )
    is_system = models.BooleanField("نقش سیستمی", default=False)
    permissions = models.ManyToManyField(
        Permission, related_name="roles", blank=True, verbose_name="مجوزها"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "نقش"
        verbose_name_plural = "نقش‌ها"
        constraints = [
            # نقش پلتفرم نباید به فروشگاه وصل باشد
            models.CheckConstraint(
                condition=Q(scope="store") | Q(store__isnull=True),
                name="role_platform_has_no_store",
            ),
            models.UniqueConstraint(
                fields=["store", "name"], name="unique_role_name_per_store"
            ),
            # نام نقش‌های آماده هم یکتا باشد
            models.UniqueConstraint(
                fields=["scope", "name"],
                condition=Q(store__isnull=True),
                name="unique_preset_role_name",
            ),
        ]

    def __str__(self):
        return self.name


class StoreMembership(models.Model):
    store = models.ForeignKey(
        "stores.Store", on_delete=models.PROTECT, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="store_memberships"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="store_memberships")
    is_active = models.BooleanField("فعال", default=True)
    invited_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "عضویت در فروشگاه"
        verbose_name_plural = "عضویت‌ها در فروشگاه"
        constraints = [
            models.UniqueConstraint(fields=["store", "user"], name="unique_store_membership"),
        ]

    def __str__(self):
        return f"{self.user_id} @ {self.store_id}"


class PlatformMembership(models.Model):
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="platform_membership"
    )
    role = models.ForeignKey(Role, on_delete=models.PROTECT, related_name="platform_memberships")
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "عضویت در پلتفرم"
        verbose_name_plural = "عضویت‌ها در پلتفرم"

    def __str__(self):
        return f"platform: {self.user_id}"