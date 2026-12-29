from django.conf import settings
from django.db import models

from apps.catalog.common.text import normalize_persian_text


class Currency(models.Model):
    """ارز: ریال (پایه)، دلار، درهم، ... (سراسری)."""

    code = models.CharField("کد ارز", max_length=10, unique=True)
    name = models.CharField("نام", max_length=100)
    symbol = models.CharField("نماد", max_length=10, blank=True)
    decimal_places = models.PositiveSmallIntegerField("تعداد رقم اعشار", default=2)
    is_base = models.BooleanField("ارز پایه", default=False)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "ارز"
        verbose_name_plural = "ارزها"
        ordering = ["-is_base", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["is_base"],
                condition=models.Q(is_base=True),
                name="pricing_single_base_currency",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({self.code})"


class ExchangeRate(models.Model):
    """نرخ ارز نسبت به ریال (سراسری، فقط‌افزودنی)."""

    currency = models.ForeignKey(
        Currency,
        verbose_name="ارز",
        on_delete=models.PROTECT,
        related_name="rates",
    )
    rate_to_irr = models.DecimalField("نرخ به ریال", max_digits=18, decimal_places=4)
    effective_from = models.DateTimeField("شروع اعتبار")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="created_exchange_rates",
    )
    note = models.CharField("یادداشت", max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "نرخ ارز"
        verbose_name_plural = "نرخ‌های ارز"
        ordering = ["-effective_from", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["currency", "effective_from"],
                name="pricing_unique_rate_per_currency_time",
            ),
            models.CheckConstraint(
                condition=models.Q(rate_to_irr__gt=0),
                name="pricing_exchange_rate_positive",
            ),
        ]

    def __str__(self):
        return f"{self.currency.code} = {self.rate_to_irr} ({self.effective_from:%Y-%m-%d %H:%M})"


class TaxClass(models.Model):
    """طبقهٔ مالیاتی مخصوص هر فروشگاه (حذف نمی‌شود، فقط غیرفعال)."""

    store = models.ForeignKey(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        related_name="tax_classes",
    )
    name = models.CharField("نام", max_length=100)
    description = models.CharField("توضیح", max_length=255, blank=True)
    is_active = models.BooleanField("فعال", default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "طبقهٔ مالیاتی"
        verbose_name_plural = "طبقه‌های مالیاتی"
        ordering = ["name", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["store", "name"],
                name="pricing_unique_tax_class_name_per_store",
            ),
        ]

    def __str__(self):
        return self.name


class TaxRate(models.Model):
    """درصد مالیات یک طبقه برای فروش حضوری و آنلاین، با تاریخ شروع (فقط‌افزودنی)."""

    tax_class = models.ForeignKey(
        TaxClass,
        verbose_name="طبقهٔ مالیاتی",
        on_delete=models.PROTECT,
        related_name="rates",
    )
    rate_percent_in_store = models.DecimalField(
        "درصد مالیات حضوری", max_digits=5, decimal_places=2
    )
    rate_percent_online = models.DecimalField(
        "درصد مالیات آنلاین", max_digits=5, decimal_places=2
    )
    effective_from = models.DateTimeField("شروع اعتبار")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="created_tax_rates",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "نرخ مالیات"
        verbose_name_plural = "نرخ‌های مالیات"
        ordering = ["-effective_from", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["tax_class", "effective_from"],
                name="pricing_unique_tax_rate_per_class_time",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    rate_percent_in_store__gte=0,
                    rate_percent_in_store__lte=100,
                ),
                name="pricing_tax_rate_in_store_range",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    rate_percent_online__gte=0,
                    rate_percent_online__lte=100,
                ),
                name="pricing_tax_rate_online_range",
            ),
        ]

    def __str__(self):
        return (
            f"{self.tax_class.name}: حضوری {self.rate_percent_in_store}٪ "
            f"، آنلاین {self.rate_percent_online}٪"
        )

class StorePricingSettings(models.Model):
    """تنظیمات قیمت‌گذاری هر فروشگاه (یک ردیف برای هر فروشگاه)."""

    store = models.OneToOneField(
        "stores.Store",
        verbose_name="فروشگاه",
        on_delete=models.PROTECT,
        related_name="pricing_settings",
    )
    reprice_enabled = models.BooleanField("بازقیمت‌گذاری خودکار", default=True)
    reprice_interval_days = models.PositiveSmallIntegerField(
        "فاصلهٔ بازقیمت‌گذاری (روز)", default=7
    )
    rounding_unit = models.PositiveIntegerField("واحد گرد کردن (ریال)", default=1000)
    prices_include_tax = models.BooleanField("قیمت‌ها شامل مالیات است", default=False)
    free_shipping_threshold_rial = models.BigIntegerField(
        "آستانهٔ ارسال رایگان (ریال)", null=True, blank=True
    )
    default_tax_class = models.ForeignKey(
        TaxClass,
        verbose_name="طبقهٔ مالیاتی پیش‌فرض",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تنظیمات قیمت‌گذاری فروشگاه"
        verbose_name_plural = "تنظیمات قیمت‌گذاری فروشگاه‌ها"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(reprice_interval_days__gte=1),
                name="pricing_reprice_interval_min_1",
            ),
            models.CheckConstraint(
                condition=models.Q(rounding_unit__gte=1),
                name="pricing_rounding_unit_min_1",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(free_shipping_threshold_rial__isnull=True)
                    | models.Q(free_shipping_threshold_rial__gte=1)
                ),
                name="pricing_store_free_threshold_min_1",
            ),
        ]

    def __str__(self):
        return f"تنظیمات قیمت‌گذاری {self.store.name}"


class ShippingRate(models.Model):
    """نرخ ارسال بر اساس مبدأ و مقصد (سراسری، فقط پلتفرم مدیریت می‌کند).

    فیلد خالی یعنی «هر مقدار». نرخ حذف نمی‌شود، فقط غیرفعال می‌شود.
    مقدار صفر یعنی ارسال رایگان (صریح).
    """

    origin_province = models.CharField(
        "استان مبدأ", max_length=100, blank=True
    )
    origin_city = models.CharField("شهر مبدأ", max_length=100, blank=True)
    destination_province = models.CharField(
        "استان مقصد", max_length=100, blank=True
    )
    destination_city = models.CharField(
        "شهر مقصد", max_length=100, blank=True
    )
    amount_rial = models.BigIntegerField("هزینهٔ ارسال (ریال)")
    is_active = models.BooleanField("فعال", default=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        verbose_name="ثبت‌کننده",
        on_delete=models.PROTECT,
        related_name="created_shipping_rates",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def save(self, *args, **kwargs):
        location_fields = (
            "origin_province",
            "origin_city",
            "destination_province",
            "destination_city",
        )
        update_fields = kwargs.get("update_fields")
        if update_fields is not None:
            update_fields = set(update_fields)

        for field in location_fields:
            value = getattr(self, field)
            normalized = normalize_persian_text(value)
            if value != normalized:
                setattr(self, field, normalized)
                if update_fields is not None:
                    update_fields.add(field)

        if update_fields is not None:
            kwargs["update_fields"] = update_fields
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "نرخ ارسال"
        verbose_name_plural = "نرخ‌های ارسال"
        ordering = ["-id"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(amount_rial__gte=0),
                name="pricing_shipping_amount_not_negative",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(origin_city="")
                    | ~models.Q(origin_province="")
                ),
                name="pricing_shipping_origin_city_needs_province",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(destination_city="")
                    | ~models.Q(destination_province="")
                ),
                name="pricing_shipping_destination_city_needs_province",
            ),
            models.UniqueConstraint(
                fields=[
                    "origin_province",
                    "origin_city",
                    "destination_province",
                    "destination_city",
                ],
                condition=models.Q(is_active=True),
                name="pricing_shipping_unique_active_route",
            ),
        ]

    def __str__(self):
        origin = "، ".join(
            x for x in (self.origin_province, self.origin_city) if x
        )
        destination = "، ".join(
            x
            for x in (self.destination_province, self.destination_city)
            if x
        )
        return (
            f"{origin or 'همه'} -> {destination or 'همه'}: "
            f"{self.amount_rial}"
        )


class PlatformShippingSettings(models.Model):
    """Shipping settings of the whole platform. Only one row.

    Until the first save there is no row and both values are empty.
    An empty default amount means "not set": a quote then fails
    instead of becoming free. An empty free threshold means "off".
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    default_amount_rial = models.BigIntegerField(null=True, blank=True)
    free_threshold_rial = models.BigIntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تنظیمات ارسال پلتفرم"
        verbose_name_plural = "تنظیمات ارسال پلتفرم"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1),
                name="pricing_shipping_settings_single_row",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(default_amount_rial__isnull=True)
                    | models.Q(default_amount_rial__gte=0)
                ),
                name="pricing_shipping_settings_default_not_negative",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(free_threshold_rial__isnull=True)
                    | models.Q(free_threshold_rial__gte=1)
                ),
                name="pricing_shipping_settings_threshold_positive",
            ),
        ]

    def __str__(self):
        return "تنظیمات ارسال پلتفرم"


class TipaxSettings(models.Model):
    """Tipax connection settings of the whole platform. Only one row.

    Until the first save there is no row. An empty address or an empty
    username means "not configured": no call is made to Tipax and there
    is no default address in the code. The password is plain text and
    is never returned by the API. synced_base_url is the api_base_url
    that the cached states and cities were read from.
    """

    id = models.PositiveSmallIntegerField(primary_key=True, default=1)
    token_url = models.CharField(max_length=300, blank=True, default="")
    api_base_url = models.CharField(max_length=300, blank=True, default="")
    username = models.CharField(max_length=150, blank=True, default="")
    password = models.CharField(max_length=200, blank=True, default="")
    synced_base_url = models.CharField(
        max_length=300, blank=True, default=""
    )
    synced_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تنظیمات تیپاکس"
        verbose_name_plural = "تنظیمات تیپاکس"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(id=1),
                name="pricing_tipax_settings_single_row",
            ),
        ]

    def __str__(self):
        return "تنظیمات تیپاکس"


class TipaxState(models.Model):
    """A state copied from Tipax. It is a cache of external data and
    not part of our address model. tipax_id is the id Tipax uses.
    search_title is the normalized title used only for matching.
    """

    tipax_id = models.IntegerField(unique=True)
    title = models.CharField(max_length=100)
    search_title = models.CharField(max_length=100, db_index=True)

    class Meta:
        verbose_name = "استان تیپاکس"
        verbose_name_plural = "استان تیپاکس"

    def __str__(self):
        return self.title


class TipaxCity(models.Model):
    """A city copied from Tipax (cache of external data).

    tipax_state_id is the Tipax state id as a plain number and not a
    foreign key, because Tipax may send a city without a state.
    """

    tipax_id = models.IntegerField(unique=True)
    tipax_state_id = models.IntegerField(
        null=True, blank=True, db_index=True
    )
    title = models.CharField(max_length=100)
    search_title = models.CharField(max_length=100, db_index=True)

    class Meta:
        verbose_name = "شهر تیپاکس"
        verbose_name_plural = "شهر تیپاکس"

    def __str__(self):
        return self.title


class TipaxShipment(models.Model):
    """One Tipax shipment of one store for one online invoice.

    A row is made before the call to Tipax, with status pending.
    A failed row stays as history and a new attempt makes a new row.
    The origin point is a plain text copy of what was sent to Tipax.
    """

    class Status(models.TextChoices):
        PENDING = "pending", "در انتظار"
        REGISTERED = "registered", "ثبت شده"
        FAILED = "failed", "ناموفق"
        CANCELLED = "cancelled", "\u0644\u063a\u0648 \u0634\u062f\u0647"

    invoice = models.ForeignKey(
        "invoices.Invoice",
        on_delete=models.PROTECT,
        related_name="tipax_shipments",
    )
    store = models.ForeignKey(
        "stores.Store",
        on_delete=models.PROTECT,
        related_name="tipax_shipments",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.PENDING,
    )
    secondary_trace_code = models.CharField(max_length=64, unique=True)
    tracking_code = models.CharField(max_length=64, blank=True)
    correlation_id = models.CharField(max_length=100, blank=True)
    error_message = models.TextField(blank=True)
    origin_latitude = models.CharField(max_length=32)
    origin_longitude = models.CharField(max_length=32)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "مرسوله تیپاکس"
        verbose_name_plural = "مرسوله‌های تیپاکس"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["invoice", "store"],
                condition=models.Q(
                    status__in=["pending", "registered"]
                ),
                name="tipax_shipment_one_active_uniq",
            ),
            models.CheckConstraint(
                condition=models.Q(
                    status__in=[
                        "pending",
                        "registered",
                        "failed",
                        "cancelled",
                    ]
                ),
                name="tipax_shipment_status_valid",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(status="registered")
                    | ~models.Q(tracking_code="")
                ),
                name="tipax_shipment_registered_has_code",
            ),
        ]

    def __str__(self):
        return self.secondary_trace_code
