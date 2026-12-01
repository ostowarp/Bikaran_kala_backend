from django.db import models
from .storage import PrivateMediaStorage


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
    province = models.CharField("استان", max_length=100, blank=True)
    city = models.CharField("شهر", max_length=100, blank=True)
    postal_code = models.CharField("کد پستی", max_length=10, blank=True)
    logo = models.ImageField(
        "لوگوی فروشگاه",
        upload_to="stores/logos/",
        blank=True,
    )
    stamp = models.ImageField(
        "مهر فروشگاه",
        upload_to="stores/stamps/",
        storage=PrivateMediaStorage(),
        blank=True,
    )
    description = models.CharField(
        "توضیحات فروشگاه",
        max_length=1000,
        blank=True,
    )
    business_category = models.ForeignKey(
        "stores.BusinessCategory",
        on_delete=models.PROTECT,
        related_name="stores",
        null=True,
        blank=True,
        verbose_name="نوع کسب و کار",
    )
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


class BusinessCategory(models.Model):
    """نوع کسب‌وکار فروشگاه (مثل «پوشاک»). جدا از دستهٔ کالا است.

    حذف نمی‌شود، فقط غیرفعال می‌شود.
    """

    name = models.CharField("نام", max_length=100, unique=True)
    slug = models.SlugField("شناسه", max_length=100, unique=True)
    is_active = models.BooleanField("فعال", default=True)
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)

    class Meta:
        verbose_name = "نوع کسب‌وکار"
        verbose_name_plural = "انواع کسب‌وکار"
        ordering = ["sort_order", "id"]

    def __str__(self):
        return self.name


class StorePrintSettings(models.Model):
    """تنظیمات چاپ فاکتور و رسید یک فروشگاه (در قالب JSON).

    تا اولین ذخیره، ردیفی ساخته نمی‌شود و مقدارهای پیش‌فرض برگردانده می‌شود.
    """

    store = models.OneToOneField(
        Store,
        on_delete=models.CASCADE,
        related_name="print_settings",
        verbose_name="فروشگاه",
    )
    config = models.JSONField("تنظیمات چاپ", default=dict)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تنظیمات چاپ فروشگاه"
        verbose_name_plural = "تنظیمات چاپ فروشگاه‌ها"

    def __str__(self):
        return f"تنظیمات چاپ فروشگاه {self.store_id}"