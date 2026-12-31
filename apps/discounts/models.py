from django.conf import settings
from django.core.exceptions import ValidationError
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


class Coupon(models.Model):
    """کد تخفیف برای فروشنده یا پلتفرم."""

    class Scope(models.TextChoices):
        STORE = "store", "فروشنده"
        PLATFORM = "platform", "پلتفرم"

    class Target(models.TextChoices):
        ORDER = "order", "کل سفارش"
        STORE = "store", "یک فروشنده خاص"
        PRODUCT = "product", "یک کالا خاص"
        CATEGORY = "category", "یک دسته خاص"

    class DiscountType(models.TextChoices):
        PERCENT = "percent", "درصدی"
        FIXED = "fixed", "مبلغ ثابت"

    code = models.CharField("کد", max_length=32, unique=True)
    scope = models.CharField("دامنه", max_length=16, choices=Scope.choices)
    store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="coupons",
    )
    target_type = models.CharField("نوع هدف", max_length=16, choices=Target.choices)
    target_store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه هدف",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    target_product = models.ForeignKey(
        "catalog.CatalogProduct",
        verbose_name="کالای کاتالوگ هدف",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="platform_coupons",
    )
    target_category = models.ForeignKey(
        "catalog.Category",
        verbose_name="دسته هدف",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="platform_coupons",
    )
    discount_type = models.CharField("نوع تخفیف", max_length=16, choices=DiscountType.choices)
    percent = models.PositiveSmallIntegerField(
        "درصد",
        validators=[MinValueValidator(MIN_PERCENT), MaxValueValidator(MAX_PERCENT)],
        null=True,
        blank=True,
    )
    fixed_amount = models.BigIntegerField("مبلغ ثابت", null=True, blank=True)
    max_discount_amount = models.BigIntegerField("سقف تخفیف", null=True, blank=True)
    min_order_amount = models.BigIntegerField("حداقل مبلغ سفارش", default=0)
    max_uses = models.PositiveIntegerField("حداکثر استفاده کل", null=True, blank=True)
    max_uses_per_user = models.PositiveIntegerField("حداکثر استفاده برای هر کاربر", null=True, blank=True)
    used_count = models.PositiveIntegerField("تعداد استفاده شده", default=0)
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
        verbose_name = "کد تخفیف"
        verbose_name_plural = "کدهای تخفیف"
        ordering = ["-created_at", "id"]
        indexes = [
            models.Index(fields=["code"], name="coupon_code_idx"),
            models.Index(fields=["scope", "is_active"], name="coupon_scope_active_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    Q(scope="store", store__isnull=False)
                    | Q(scope="platform", store__isnull=True)
                ),
                name="coupon_scope_matches_store",
            ),
            models.CheckConstraint(
                condition=(
                    Q(target_type="order", target_store__isnull=True, target_product__isnull=True, target_category__isnull=True)
                    | Q(target_type="store", target_store__isnull=False, target_product__isnull=True, target_category__isnull=True)
                    | Q(target_type="product", target_store__isnull=True, target_product__isnull=False, target_category__isnull=True)
                    | Q(target_type="category", target_store__isnull=True, target_product__isnull=True, target_category__isnull=False)
                ),
                name="coupon_target_matches",
            ),
            models.CheckConstraint(
                condition=(
                    Q(discount_type="percent", percent__isnull=False, fixed_amount__isnull=True)
                    | Q(discount_type="fixed", percent__isnull=True, fixed_amount__isnull=False)
                ),
                name="coupon_discount_type_matches",
            ),
            models.CheckConstraint(
                condition=Q(percent__gte=MIN_PERCENT, percent__lte=MAX_PERCENT),
                name="coupon_percent_range",
            ),
            models.CheckConstraint(
                condition=Q(fixed_amount__gte=0),
                name="coupon_fixed_amount_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(max_discount_amount__isnull=True) | Q(max_discount_amount__gte=0),
                name="coupon_max_discount_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(min_order_amount__gte=0),
                name="coupon_min_order_non_negative",
            ),
            models.CheckConstraint(
                condition=Q(max_uses__isnull=True) | Q(max_uses__gt=0),
                name="coupon_max_uses_positive",
            ),
            models.CheckConstraint(
                condition=Q(max_uses_per_user__isnull=True) | Q(max_uses_per_user__gt=0),
                name="coupon_max_uses_per_user_positive",
            ),
            models.CheckConstraint(
                condition=(
                    Q(starts_at__isnull=True)
                    | Q(ends_at__isnull=True)
                    | Q(ends_at__gt=F("starts_at"))
                ),
                name="coupon_end_after_start",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.code:
            self.code = self.code.upper()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.code} ({self.get_scope_display()})"


class CouponRedemption(models.Model):
    """ثبت استفاده از یک کوپن در یک فاکتور."""

    coupon = models.ForeignKey(
        Coupon,
        on_delete=models.PROTECT,
        related_name="redemptions",
    )
    invoice = models.ForeignKey(
        "invoices.Invoice",
        on_delete=models.PROTECT,
        related_name="coupon_redemptions",
    )
    buyer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="+",
    )
    discount_amount = models.BigIntegerField("مبلغ تخفیف اعمال‌شده")
    redeemed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "استفاده کوپن"
        verbose_name_plural = "استفاده‌های کوپن"
        ordering = ["-redeemed_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["coupon", "invoice"],
                name="coupon_redemption_unique_per_invoice",
            ),
        ]

    def __str__(self):
        return f"{self.coupon.code} @ {self.invoice.number}"