from django.db import models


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