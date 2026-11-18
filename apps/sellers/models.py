from django.conf import settings
from django.db import models


class SellerType(models.TextChoices):
    PERSONAL = "personal", "حقیقی (شخص / کسب‌وکار خانگی)"
    BUSINESS = "business", "حقوقی (فروشگاه / شرکت)"


class SellerStatus(models.TextChoices):
    INCOMPLETE = "incomplete", "ناقص"
    PENDING_REVIEW = "pending_review", "در انتظار بررسی"
    ACTIVE = "active", "فعال"
    REJECTED = "rejected", "رد شده"
    SUSPENDED = "suspended", "تعلیق"


class Seller(models.Model):
    owner = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="seller",
        verbose_name="مالک",
    )
    seller_type = models.CharField("نوع فروشنده", max_length=20, choices=SellerType.choices)
    name = models.CharField("نام فروشنده", max_length=150)
    phone_number = models.CharField("شماره تماس", max_length=11)
    status = models.CharField(
        "وضعیت",
        max_length=20,
        choices=SellerStatus.choices,
        default=SellerStatus.INCOMPLETE,
        db_index=True,
    )
    status_reason = models.TextField("دلیل آخرین تغییر وضعیت", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "فروشنده"
        verbose_name_plural = "فروشندگان"

    def __str__(self):
        return self.name