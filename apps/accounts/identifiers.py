# تمام منطق «تمیزکردن شماره موبایل و ایمیل» یک‌جا است تا در مدل، منیجر، ورود و بعداً Serializerها تکرار نشود.

import re

from django.core.validators import RegexValidator

# ارقام فارسی و عربی به انگلیسی (۲۰ کاراکتر مبدأ، ۲۰ کاراکتر مقصد)
_DIGIT_MAP = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "0123456789" * 2)

phone_number_validator = RegexValidator(
    regex=r"^09\d{9}$",
    message="شماره موبایل باید با 09 شروع شود و ۱۱ رقم باشد.",
)


def normalize_phone_number(raw: str) -> str:
    """شماره را به قالب استاندارد 09xxxxxxxxx تبدیل می‌کند.

    نمونه ورودی‌ها: ۰۹۱۲۱۲۳۴۵۶۷ ، +989121234567 ، 00989121234567 ،
    989121234567 ، 9121234567
    """
    value = raw.strip().translate(_DIGIT_MAP)
    value = re.sub(r"[\s\-()]", "", value)

    if value.startswith("+98"):
        value = "0" + value[3:]
    elif value.startswith("0098"):
        value = "0" + value[4:]
    elif value.startswith("98") and len(value) == 12:
        value = "0" + value[2:]
    elif value.startswith("9") and len(value) == 10:
        value = "0" + value
    return value


def normalize_email(raw: str) -> str:
    """ایمیل را trim و lowercase می‌کند تا یکتایی درست کار کند."""
    return raw.strip().lower()