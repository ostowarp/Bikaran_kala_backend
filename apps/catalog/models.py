from django.db import models
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator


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
    """دسته‌بندی سراسری سایت (درختی، حداکثر ۵ سطح). فقط ادمین پلتفرم مدیریتش می‌کند."""

    MAX_DEPTH = 5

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
    logo = models.ImageField("لوگو", upload_to="brands/logos/", blank=True)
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
    logo = models.ImageField("لوگو", upload_to="brands/request-logos/", blank=True)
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



class CatalogProduct(models.Model):
    """کالای کاتالوگ سراسری. قیمت و موجودی روی این مدل نمی‌آید؛ به واریانت‌ها وصل می‌شود."""

    MAX_VARIANTS = 100

    class Status(models.TextChoices):
        DRAFT = "draft", "پیش‌نویس"
        PENDING = "pending", "در انتظار تأیید"
        APPROVED = "approved", "تأیید شده"
        REJECTED = "rejected", "رد شده"

    name = models.CharField("نام کالا", max_length=255)
    english_name = models.CharField("نام انگلیسی", max_length=255, blank=True)
    brand = models.ForeignKey(
        Brand,
        verbose_name="برند",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="products",
    )
    category = models.ForeignKey(
        Category,
        verbose_name="دسته",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="products",
    )
    unit = models.ForeignKey(
        Unit,
        verbose_name="واحد",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="products",
    )
    description = models.TextField("توضیح", blank=True)
    status = models.CharField(
        "وضعیت", max_length=20, choices=Status.choices, default=Status.DRAFT
    )
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="سازنده",
        on_delete=models.PROTECT,
        related_name="created_catalog_products",
    )
    created_by_store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه سازنده",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="catalog_products",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at", "id"]
        indexes = [
            models.Index(
                fields=["status", "created_by_store"],
                name="catprod_status_store_idx",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_status_display()})"


class ProductVariant(models.Model):
    """واریانت کالا (مثلاً «قرمز ۱۲۸ گیگ»). کالای بدون تنوع یک واریانت پیش‌فرض دارد."""

    product = models.ForeignKey(
        CatalogProduct,
        verbose_name="کالا",
        on_delete=models.CASCADE,
        related_name="variants",
    )
    name = models.CharField("نام واریانت", max_length=255, blank=True)
    is_default = models.BooleanField("پیش‌فرض", default=False)
    is_active = models.BooleanField("فعال", default=True)
    weight_grams = models.PositiveIntegerField(
        "وزن (گرم)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(1_000_000)],
    )
    length_mm = models.PositiveIntegerField(
        "طول (میلی‌متر)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(100_000)],
    )
    width_mm = models.PositiveIntegerField(
        "عرض (میلی‌متر)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(100_000)],
    )
    height_mm = models.PositiveIntegerField(
        "ارتفاع (میلی‌متر)",
        null=True,
        blank=True,
        validators=[MinValueValidator(1), MaxValueValidator(100_000)],
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-is_default", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(is_default=True),
                name="uniq_default_variant_per_product",
            ),
            models.CheckConstraint(
                condition=models.Q(weight_grams__isnull=True)
                | models.Q(weight_grams__gte=1, weight_grams__lte=1_000_000),
                name="cat_variant_weight_range",
            ),
            models.CheckConstraint(
                condition=models.Q(length_mm__isnull=True)
                | models.Q(length_mm__gte=1, length_mm__lte=100_000),
                name="cat_variant_length_range",
            ),
            models.CheckConstraint(
                condition=models.Q(width_mm__isnull=True)
                | models.Q(width_mm__gte=1, width_mm__lte=100_000),
                name="cat_variant_width_range",
            ),
            models.CheckConstraint(
                condition=models.Q(height_mm__isnull=True)
                | models.Q(height_mm__gte=1, height_mm__lte=100_000),
                name="cat_variant_height_range",
            ),
        ]

    def __str__(self):
        return f"{self.product_id}: {self.name or 'پیش‌فرض'}"


class VariantOptionValue(models.Model):
    """مقدار تنوع یک واریانت: مثلاً رنگ ← قرمز."""

    variant = models.ForeignKey(
        ProductVariant,
        verbose_name="واریانت",
        on_delete=models.CASCADE,
        related_name="option_values",
    )
    attribute = models.ForeignKey(
        Attribute,
        verbose_name="ویژگی",
        on_delete=models.PROTECT,
        related_name="variant_values",
    )
    option = models.ForeignKey(
        AttributeOption,
        verbose_name="گزینه",
        on_delete=models.PROTECT,
        related_name="variant_values",
    )

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["variant", "attribute"],
                name="uniq_variant_attribute_value",
            ),
        ]

    def __str__(self):
        return f"{self.variant_id}: {self.attribute_id}={self.option_id}"


class ProductSpecValue(models.Model):
    """مشخصهٔ فنی کالا (مثلاً اندازهٔ صفحه ← ۶٫۵). دقیقاً یکی از چهار ستون مقدار پر است."""

    product = models.ForeignKey(
        CatalogProduct,
        verbose_name="کالا",
        on_delete=models.CASCADE,
        related_name="spec_values",
    )
    attribute = models.ForeignKey(
        Attribute,
        verbose_name="ویژگی",
        on_delete=models.PROTECT,
        related_name="spec_values",
    )
    option = models.ForeignKey(
        AttributeOption,
        verbose_name="گزینه",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="spec_values",
    )
    value_number = models.DecimalField(
        "مقدار عددی", max_digits=18, decimal_places=4, null=True, blank=True
    )
    value_boolean = models.BooleanField("مقدار بله/خیر", null=True, blank=True)
    value_text = models.TextField("مقدار متنی", null=True, blank=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        option__isnull=False,
                        value_number__isnull=True,
                        value_boolean__isnull=True,
                        value_text__isnull=True,
                    )
                    | models.Q(
                        option__isnull=True,
                        value_number__isnull=False,
                        value_boolean__isnull=True,
                        value_text__isnull=True,
                    )
                    | models.Q(
                        option__isnull=True,
                        value_number__isnull=True,
                        value_boolean__isnull=False,
                        value_text__isnull=True,
                    )
                    | models.Q(
                        option__isnull=True,
                        value_number__isnull=True,
                        value_boolean__isnull=True,
                        value_text__isnull=False,
                    )
                ),
                name="spec_value_exactly_one",
            ),
            models.UniqueConstraint(
                fields=["product", "attribute", "option"],
                condition=models.Q(option__isnull=False),
                name="uniq_spec_option_per_product",
            ),
            models.UniqueConstraint(
                fields=["product", "attribute"],
                condition=models.Q(option__isnull=True),
                name="uniq_spec_plain_per_product",
            ),
        ]

    def __str__(self):
        return f"{self.product_id}: {self.attribute_id}"


class Barcode(models.Model):
    """بارکد؛ در کل پلتفرم فقط به یک کالا تعلق دارد."""

    MIN_LENGTH = 8
    MAX_LENGTH = 14

    code = models.CharField("بارکد", max_length=14, unique=True)
    product = models.ForeignKey(
        CatalogProduct,
        verbose_name="کالا",
        on_delete=models.PROTECT,
        related_name="barcodes",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="created_barcodes",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]

    def __str__(self):
        return self.code


class VariantBarcode(models.Model):
    """اتصال بارکد به واریانت. چند واریانت یک کالا می‌توانند بارکد مشترک داشته باشند."""

    variant = models.ForeignKey(
        ProductVariant,
        verbose_name="واریانت",
        on_delete=models.CASCADE,
        related_name="variant_barcodes",
    )
    barcode = models.ForeignKey(
        Barcode,
        verbose_name="بارکد",
        on_delete=models.CASCADE,
        related_name="variant_links",
    )
    is_primary = models.BooleanField("بارکد اصلی", default=False)

    class Meta:
        ordering = ["-is_primary", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["variant", "barcode"],
                name="uniq_variant_barcode_pair",
            ),
            models.UniqueConstraint(
                fields=["variant"],
                condition=models.Q(is_primary=True),
                name="uniq_primary_barcode_per_variant",
            ),
        ]

    def __str__(self):
        return f"{self.variant_id}: {self.barcode_id}"


class ProductImage(models.Model):
    """عکس یک کالا؛ اختیاری می‌تواند مخصوص یک واریانت باشد."""

    MAX_PER_PRODUCT = 10

    product = models.ForeignKey(
        CatalogProduct,
        on_delete=models.CASCADE,
        related_name="images",
        verbose_name="کالا",
    )
    variant = models.ForeignKey(
        ProductVariant,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="images",
        verbose_name="واریانت",
    )
    image = models.ImageField("تصویر", upload_to="products/images/")
    is_main = models.BooleanField("تصویر اصلی", default=False)
    sort_order = models.PositiveIntegerField("ترتیب", default=0)
    created_at = models.DateTimeField("تاریخ ثبت", auto_now_add=True)

    class Meta:
        verbose_name = "تصویر کالا"
        verbose_name_plural = "تصاویر کالا"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["product"],
                condition=models.Q(is_main=True),
                name="cat_product_image_one_main",
            ),
        ]

    def __str__(self):
        return f"{self.product_id} / {self.pk}"

        
class StoreProduct(models.Model):
    """یک واریانت کاتالوگ در یک فروشگاه؛ بدون کپی‌کردن مشخصات کالا."""

    store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        related_name="store_products",
    )
    variant = models.ForeignKey(
        ProductVariant,
        verbose_name="واریانت",
        on_delete=models.PROTECT,
        related_name="store_products",
    )
    sku = models.CharField("کد داخلی فروشگاه", max_length=64, blank=True, default="")
    tax_class = models.ForeignKey(
        "pricing.TaxClass",
        verbose_name="کلاس مالیاتی",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="store_products",
    )
    warranty_days = models.PositiveIntegerField(
        "مدت گارانتی (روز)",
        default=0,
        validators=[MaxValueValidator(3650)],
    )
    warranty_provider = models.CharField(
        "ارائه‌دهندهٔ گارانتی",
        max_length=100,
        blank=True,
        default="",
    )
    is_active = models.BooleanField("فعال در فروشگاه", default=True)
    online_enabled = models.BooleanField(
        "عرضه در بازارگاه",
        default=False,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="created_store_products",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "کالای فروشگاه"
        verbose_name_plural = "کالاهای فروشگاه"
        ordering = ["-created_at", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "variant"],
                name="cat_store_variant_unique",
            ),
            models.UniqueConstraint(
                fields=["store", "sku"],
                condition=~models.Q(sku=""),
                name="cat_store_sku_when_set_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    warranty_days__gte=0,
                    warranty_days__lte=3650,
                ),
                name="cat_sp_warranty_days_range",
            ),
        ]

    def __str__(self):
        return f"{self.store_id} / {self.variant_id}"


class PriceKind(models.TextChoices):
    PURCHASE = "purchase", "قیمت خرید"
    SALE = "sale", "قیمت فروش"
    WHOLESALE = "wholesale", "قیمت عمده"


class StorePrice(models.Model):
    """قیمت فعلی یک کالای فروشگاه؛ برای هر نوع قیمت حداکثر یک ردیف."""

    store_product = models.ForeignKey(
        StoreProduct,
        verbose_name="کالای فروشگاه",
        on_delete=models.PROTECT,
        related_name="prices",
    )
    kind = models.CharField("نوع قیمت", max_length=16, choices=PriceKind.choices)
    amount = models.DecimalField("مبلغ", max_digits=18, decimal_places=4)
    currency = models.ForeignKey(
        "pricing.Currency",
        verbose_name="ارز",
        on_delete=models.PROTECT,
        related_name="store_prices",
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="آخرین ویرایش‌کننده",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "قیمت کالای فروشگاه"
        verbose_name_plural = "قیمت‌های کالای فروشگاه"
        ordering = ["kind", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["store_product", "kind"],
                name="cat_price_kind_unique",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0),
                name="cat_price_amount_positive",
            ),
        ]

    def __str__(self):
        return f"{self.store_product_id} / {self.kind} / {self.amount}"


class PriceHistory(models.Model):
    """تاریخچهٔ تغییر قیمت؛ فقط افزوده می‌شود. قیمت قبلی در اولین ثبت خالی است."""

    store_product = models.ForeignKey(
        StoreProduct,
        verbose_name="کالای فروشگاه",
        on_delete=models.PROTECT,
        related_name="price_history",
    )
    kind = models.CharField("نوع قیمت", max_length=16, choices=PriceKind.choices)
    old_amount = models.DecimalField(
        "مبلغ قبلی", max_digits=18, decimal_places=4, null=True, blank=True
    )
    old_currency = models.ForeignKey(
        "pricing.Currency",
        verbose_name="ارز قبلی",
        on_delete=models.PROTECT,
        related_name="+",
        null=True,
        blank=True,
    )
    new_amount = models.DecimalField("مبلغ جدید", max_digits=18, decimal_places=4)
    new_currency = models.ForeignKey(
        "pricing.Currency",
        verbose_name="ارز جدید",
        on_delete=models.PROTECT,
        related_name="+",
    )
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="تغییردهنده",
        on_delete=models.PROTECT,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "تاریخچهٔ قیمت"
        verbose_name_plural = "تاریخچهٔ قیمت‌ها"
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(
                fields=["store_product", "kind", "-created_at"],
                name="cat_pricehist_lookup_idx",
            ),
        ]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(new_amount__gt=0),
                name="cat_hist_new_amount_positive",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(old_amount__isnull=True, old_currency__isnull=True)
                    | models.Q(
                        old_amount__isnull=False,
                        old_currency__isnull=False,
                        old_amount__gt=0,
                    )
                ),
                name="cat_hist_old_pair_valid",
            ),
        ]

    def __str__(self):
        return f"{self.store_product_id} / {self.kind} / {self.new_amount}"


class StoreCategory(models.Model):
    """دستهٔ شخصی یک فروشگاه (مثل قفسه‌های فروشگاه).

    فقط برای چینش داخلی همان فروشگاه است و روی کاتالوگ اثری ندارد.
    """

    MAX_DEPTH = 3
    MAX_PER_PRODUCT = 10

    store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        related_name="store_categories",
    )
    parent = models.ForeignKey(
        "self",
        verbose_name="والد",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="children",
    )
    name = models.CharField("نام", max_length=100)
    sort_order = models.PositiveIntegerField("ترتیب نمایش", default=0)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [
            # NULL با NULL برابر حساب نمی‌شود؛ پس یکتایی برای ریشه جدا تعریف شده.
            models.UniqueConstraint(
                fields=["store", "parent", "name"],
                condition=models.Q(parent__isnull=False),
                name="cat_storecat_child_name_unique",
            ),
            models.UniqueConstraint(
                fields=["store", "name"],
                condition=models.Q(parent__isnull=True),
                name="cat_storecat_root_name_unique",
            ),
        ]

    def __str__(self):
        return self.name


class StoreProductCategory(models.Model):
    """اتصال یک کالای فروشگاه به یک دستهٔ شخصی (هر کالا می‌تواند چند دسته داشته باشد)."""

    store_product = models.ForeignKey(
        StoreProduct,
        verbose_name="کالای فروشگاه",
        on_delete=models.PROTECT,
        related_name="category_links",
    )
    store_category = models.ForeignKey(
        StoreCategory,
        verbose_name="دستهٔ فروشگاه",
        on_delete=models.PROTECT,
        related_name="product_links",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(
                fields=["store_product", "store_category"],
                name="cat_spc_pair_unique",
            ),
        ]

    def __str__(self):
        return f"{self.store_product_id} -> {self.store_category_id}"