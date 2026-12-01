from apps.stores.models import StorePrintSettings

from .rules import default_config, merge_with_defaults


def get_print_settings(store):
    """تنظیمات چاپ فروشگاه، همیشه کامل.

    اگر چیزی ذخیره نشده باشد، پیش‌فرض‌ها برمی‌گردد (و ردیفی ساخته نمی‌شود).
    کلیدهایی که در ردیف ذخیره‌شده نیستند، مقدار پیش‌فرض می‌گیرند.
    """
    row = StorePrintSettings.objects.filter(store=store).first()
    if row is None:
        return default_config()
    return merge_with_defaults(row.config)