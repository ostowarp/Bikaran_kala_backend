from apps.pricing.models import StorePricingSettings


def get_pricing_settings(store):
    """تنظیمات ذخیره‌شدهٔ فروشگاه.

    اگر هنوز ردیفی نباشد، نمونهٔ ذخیره‌نشده با مقدارهای پیش‌فرض برمی‌گردد
    (چیزی در دیتابیس نوشته نمی‌شود).
    """
    row = (
        StorePricingSettings.objects.select_related("default_tax_class")
        .filter(store=store)
        .first()
    )
    return row if row is not None else StorePricingSettings(store=store)