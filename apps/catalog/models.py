from django.db import models
from django.conf import settings


class Unit(models.Model):
    """واحد اندازه‌گیری: کیلوگرم، عدد، گیگابایت، ..."""

    code = models.CharField("کد", max_length=50, unique=True)
    name = models.CharField("نام", max_length=100)
    symbol = models.CharField("نماد", max_length=20, blank=True)
    allows_decimal = models.BooleanField("اعشار مجاز", default=True)
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class Attribute(models.Model):
    """ویژگی محصول: رنگ، حافظه داخلی، سایز، ..."""

    class ValueType(models.TextChoices):
        SELECT = "select", "انتخابی (تک‌گزینه)"
        MULTI_SELECT = "multi_select", "انتخابی (چندگزینه)"
        COLOR = "color", "رنگ"
        BOOLEAN = "boolean", "بله/خیر"
        NUMBER = "number", "عدد"
        TEXT = "text", "متن"

    # انواعی که گزینه دارند
    OPTION_TYPES = frozenset({ValueType.SELECT, ValueType.MULTI_SELECT, ValueType.COLOR})
    # انواعی که می‌توانند واحد داشته باشند
    UNIT_TYPES = frozenset({ValueType.NUMBER, ValueType.SELECT, ValueType.MULTI_SELECT})

    code = models.CharField("کد", max_length=50, unique=True)
    name = models.CharField("نام", max_length=100)
    value_type = models.CharField("نوع مقدار", max_length=20, choices=ValueType.choices)
    unit = models.ForeignKey(
        Unit,
        verbose_name="واحد",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="attributes",
    )
    help_text = models.CharField("راهنما", max_length=255, blank=True)
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]

    def __str__(self):
        return f"{self.name} ({self.code})"


class AttributeOption(models.Model):
    """گزینهٔ یک ویژگی: مثلاً «قرمز» برای رنگ یا «۱۲۸ گیگ» برای حافظه."""

    attribute = models.ForeignKey(
        Attribute, on_delete=models.CASCADE, related_name="options"
    )
    label = models.CharField("عنوان", max_length=100)
    value = models.CharField("مقدار (کد داخلی)", max_length=50)
    color_code = models.CharField("کد رنگ", max_length=7, blank=True)
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["attribute", "value"], name="uniq_option_value_per_attribute"
            ),
            models.UniqueConstraint(
                fields=["attribute", "label"], name="uniq_option_label_per_attribute"
            ),
        ]

    def __str__(self):
        return f"{self.attribute.code}: {self.label}"

class Category(models.Model):
    """دسته‌بندی سراسری سایت (درختی، حداکثر ۳ سطح). فقط ادمین پلتفرم مدیریتش می‌کند."""

    MAX_DEPTH = 3

    parent = models.ForeignKey(
        "self",
        verbose_name="والد",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )
    name = models.CharField("نام", max_length=100)
    slug = models.SlugField("نامک", max_length=100, unique=True)
    icon = models.CharField("آیکون/ایموجی", max_length=50, blank=True)
    description = models.TextField("توضیح", blank=True)
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)

    seo_title = models.CharField("عنوان سئو", max_length=120, blank=True)
    seo_description = models.CharField("توضیح سئو", max_length=300, blank=True)
    seo_keywords = models.CharField("کلیدواژه‌های سئو", max_length=255, blank=True)
    noindex = models.BooleanField("عدم ایندکس در موتور جستجو", default=False)

    is_active = models.BooleanField("فعال در سایت", default=True)
    show_in_menu = models.BooleanField("نمایش در منوی اصلی", default=False)
    is_featured = models.BooleanField("ویژه", default=False)

    default_unit = models.ForeignKey(
        Unit,
        verbose_name="واحد پیش‌فرض",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="default_for_categories",
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            # در PostgreSQL مقدار NULL با NULL برابر حساب نمی‌شود؛
            # برای همین یکتایی نام برای دسته‌های ریشه جدا تعریف شده است.
            models.UniqueConstraint(
                fields=["parent", "name"],
                condition=models.Q(parent__isnull=False),
                name="uniq_category_name_per_parent",
            ),
            models.UniqueConstraint(
                fields=["name"],
                condition=models.Q(parent__isnull=True),
                name="uniq_root_category_name",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.slug})"

class CategoryAttribute(models.Model):
    """ویژگی مجاز یک دسته (مثلاً دستهٔ «موبایل» ← رنگ و حافظه داخلی)."""

    class Role(models.TextChoices):
        SPEC = "spec", "مشخصات"
        VARIANT = "variant", "ویژگی تنوع (واریانت)"

    # ویژگی‌هایی که می‌توانند نقش واریانت داشته باشند
    VARIANT_VALUE_TYPES = frozenset(
        {Attribute.ValueType.SELECT, Attribute.ValueType.COLOR}
    )
    # همهٔ انواع به‌جز متن آزاد قابل فیلتر هستند
    FILTERABLE_VALUE_TYPES = frozenset(
        {
            Attribute.ValueType.SELECT,
            Attribute.ValueType.MULTI_SELECT,
            Attribute.ValueType.COLOR,
            Attribute.ValueType.BOOLEAN,
            Attribute.ValueType.NUMBER,
        }
    )

    category = models.ForeignKey(
        Category,
        verbose_name="دسته",
        on_delete=models.PROTECT,
        related_name="attribute_links",
    )
    attribute = models.ForeignKey(
        Attribute,
        verbose_name="ویژگی",
        on_delete=models.PROTECT,
        related_name="category_links",
    )
    role = models.CharField(
        "نقش", max_length=10, choices=Role.choices, default=Role.SPEC
    )
    is_required = models.BooleanField("اجباری", default=False)
    is_filterable = models.BooleanField("قابل فیلتر", default=False)
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["category", "attribute"], name="uniq_category_attribute"
            ),
        ]

    def __str__(self):
        return f"{self.category.slug}: {self.attribute.code} ({self.role})"


        

class Brand(models.Model):
    """برند محصول. فقط ادمین پلتفرم مدیریتش می‌کند."""


    name = models.CharField("نام برند", max_length=100, unique=True)
    slug = models.SlugField("نامک", max_length=100, unique=True)
    logo_url = models.URLField("آدرس لوگو", max_length=500, blank=True)
    short_description = models.CharField("توضیح کوتاه", max_length=255, blank=True)
    website = models.URLField("وب‌سایت", max_length=255, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


    class Meta:
        ordering = ["name", "id"]


    def __str__(self):
        return f"{self.name} ({self.slug})"




class BrandRequest(models.Model):
    """درخواست فروشنده برای افزودن برند جدید به کاتالوگ. تا تأیید ادمین، برند ساخته نمی‌شود."""


    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار بررسی"
        APPROVED = "approved", "تأیید شده"
        REJECTED = "rejected", "رد شده"


    store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        related_name="brand_requests",
    )
    requested_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="درخواست‌دهنده",
        on_delete=models.PROTECT,
        related_name="brand_requests",
    )
    proposed_name = models.CharField("نام پیشنهادی", max_length=100)
    logo_url = models.URLField("آدرس لوگو", max_length=500, blank=True)
    short_description = models.CharField("توضیح کوتاه", max_length=255, blank=True)
    website = models.URLField("وب‌سایت", max_length=255, blank=True)
    status = models.CharField(
        "وضعیت", max_length=20, choices=Status.choices, default=Status.PENDING
    )
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="بررسی‌کننده",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="reviewed_brand_requests",
    )
    reviewed_at = models.DateTimeField("زمان بررسی", null=True, blank=True)
    rejection_reason = models.CharField("دلیل رد", max_length=255, blank=True)
    brand = models.ForeignKey(
        Brand,
        verbose_name="برند ایجادشده",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="requests",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


    class Meta:
        ordering = ["-created_at", "id"]


    def __str__(self):
        return f"{self.proposed_name} ({self.get_status_display()})"
