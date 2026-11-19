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

    

class SellerLegalInfo(models.Model):
    """اطلاعات هویتی و بانکی فروشنده (حساس: هرگز در لاگ و فهرست‌ها نمایش داده نشود)."""

    seller = models.OneToOneField(
        Seller,
        on_delete=models.CASCADE,
        related_name="legal_info",
        verbose_name="فروشنده",
    )
    national_id = models.CharField("کد ملی", max_length=10)
    sheba = models.CharField("شماره شبا", max_length=26)
    account_holder_name = models.CharField("نام صاحب حساب", max_length=150)

    # فقط برای فروشنده‌ی حقوقی (business)
    company_name = models.CharField("نام شرکت", max_length=150, blank=True)
    company_national_id = models.CharField("شناسه ملی شرکت", max_length=11, blank=True)
    registration_number = models.CharField("شماره ثبت", max_length=30, blank=True)
    economic_code = models.CharField("کد اقتصادی", max_length=20, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "اطلاعات حقوقی فروشنده"
        verbose_name_plural = "اطلاعات حقوقی فروشندگان"

    def __str__(self):
        return f"legal info of seller #{self.seller_id}"