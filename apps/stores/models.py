from django.db import models


class StoreStatus(models.TextChoices):
    PENDING = "pending", "در انتظار تایید"
    ACTIVE = "active", "فعال"
    SUSPENDED = "suspended", "تعلیق"


class Store(models.Model):
    seller = models.ForeignKey(
        "sellers.Seller",
        on_delete=models.PROTECT,
        related_name="stores",
        verbose_name="فروشنده مالک",
    )
    name = models.CharField("نام فروشگاه", max_length=150)
    slug = models.SlugField("شناسه آدرس (Slug)", max_length=150, unique=True, allow_unicode=True)
    phone_number = models.CharField("شماره تماس فروشگاه", max_length=11)
    address = models.TextField("آدرس فروشگاه", blank=True)
    status = models.CharField(
        "وضعیت",
        max_length=20,
        choices=StoreStatus.choices,
        default=StoreStatus.PENDING,
        db_index=True,
    )
    status_reason = models.TextField("دلیل آخرین تغییر وضعیت", blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "فروشگاه"
        verbose_name_plural = "فروشگاه‌ها"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} ({self.seller.name})"