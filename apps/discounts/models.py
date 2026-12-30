from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Q

MIN_PERCENT = 1
MAX_PERCENT = 99


class Discount(models.Model):
    """تخفیف درصدی یک فروشگاه روی یک کالای فروشگاه یا یک دستهٔ شخصی.

    قیمت جدیدی ذخیره نمی‌شود؛ قیمت بعد از تخفیف هنگام نمایش
    از روی قیمت فروش حساب می‌شود.
    """

    class Channel(models.TextChoices):
        MARKETPLACE = "marketplace", "بازارگاه"
        STORE_ONLINE = "store_online", "فروش آنلاین فروشگاه"
        ALL = "all", "همه"

    store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        related_name="discounts",
    )
    store_product = models.ForeignKey(
        "catalog.StoreProduct",
        verbose_name="کالای فروشگاه",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="discounts",
    )
    store_category = models.ForeignKey(
        "catalog.StoreCategory",
        verbose_name="دستهٔ فروشگاه",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="discounts",
    )
    percent = models.PositiveSmallIntegerField(
        "درصد تخفیف",
        validators=[MinValueValidator(MIN_PERCENT), MaxValueValidator(MAX_PERCENT)],
    )
    starts_at = models.DateTimeField("شروع", null=True, blank=True)
    ends_at = models.DateTimeField("پایان", null=True, blank=True)
    channel = models.CharField(
        "کانال",
        max_length=16,
        choices=Channel.choices,
        default=Channel.ALL,
    )
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تخفیف"
        verbose_name_plural = "تخفیف‌ها"
        ordering = ["-created_at", "id"]
        indexes = [
            models.Index(fields=["store", "is_active"], name="discount_store_active_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(store_product__isnull=False, store_category__isnull=True)
                    | Q(store_product__isnull=True, store_category__isnull=False)
                ),
                name="discount_exactly_one_target",
            ),
            models.CheckConstraint(
                condition=Q(percent__gte=MIN_PERCENT, percent__lte=MAX_PERCENT),
                name="discount_percent_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(starts_at__isnull=True)
                    | Q(ends_at__isnull=True)
                    | Q(ends_at__gt=F("starts_at"))
                ),
                name="discount_end_after_start",
            ),
        ]

    def __str__(self):
        return f"{self.percent}% ({self.store_id})"


class PlatformDiscount(models.Model):
    """تخفیف درصدی پلتفرم؛ فقط برای بازارگاه.

    هدف: همهٔ کالاها، یک کالای کاتالوگ، یا یک دستهٔ سراسری
    (زیردسته‌های آن هم شامل می‌شوند).
    """

    class Target(models.TextChoices):
        ALL = "all", "همهٔ کالاها"
        PRODUCT = "product", "یک کالای کاتالوگ"
        CATEGORY = "category", "یک دستهٔ سراسری"

    target_type = models.CharField(
        "نوع هدف", max_length=16, choices=Target.choices
    )
    catalog_product = models.ForeignKey(
        "catalog.CatalogProduct",
        verbose_name="کالای کاتالوگ",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="platform_discounts",
    )
    category = models.ForeignKey(
        "catalog.Category",
        verbose_name="دستهٔ سراسری",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="platform_discounts",
    )
    percent = models.PositiveSmallIntegerField(
        "درصد تخفیف",
        validators=[
            MinValueValidator(MIN_PERCENT),
            MaxValueValidator(MAX_PERCENT),
        ],
    )
    starts_at = models.DateTimeField("شروع", null=True, blank=True)
    ends_at = models.DateTimeField("پایان", null=True, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تخفیف پلتفرم"
        verbose_name_plural = "تخفیف‌های پلتفرم"
        ordering = ["-created_at", "id"]
        indexes = [
            models.Index(
                fields=["is_active", "target_type"],
                name="platform_discount_active_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(
                        target_type="all",
                        catalog_product__isnull=True,
                        category__isnull=True,
                    )
                    | Q(
                        target_type="product",
                        catalog_product__isnull=False,
                        category__isnull=True,
                    )
                    | Q(
                        target_type="category",
                        catalog_product__isnull=True,
                        category__isnull=False,
                    )
                ),
                name="platform_discount_target_matches",
            ),
            models.CheckConstraint(
                condition=Q(
                    percent__gte=MIN_PERCENT, percent__lte=MAX_PERCENT
                ),
                name="platform_discount_percent_range",
            ),
            models.CheckConstraint(
                condition=(
                    Q(starts_at__isnull=True)
                    | Q(ends_at__isnull=True)
                    | Q(ends_at__gt=F("starts_at"))
                ),
                name="platform_discount_end_after_start",
            ),
        ]

    def __str__(self):
        return f"{self.percent}% ({self.target_type})"