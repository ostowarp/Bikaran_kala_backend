"""اعتبارسنجی کد ملی و شبا (توابع ساده، بدون وابستگی به دیتابیس)."""
import re

_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
_TABLE = {ord(c): str(i) for i, c in enumerate(_PERSIAN_DIGITS)}
_TABLE.update({ord(c): str(i) for i, c in enumerate(_ARABIC_DIGITS)})

_SHEBA_PATTERN = re.compile(r"^IR\d{24}$")


def normalize_digits(value):
    """ارقام فارسی و عربی را انگلیسی می‌کند و فاصله‌های دو سر را برمی‌دارد."""
    if not isinstance(value, str):
        return ""
    return value.translate(_TABLE).strip()


def normalize_sheba(value):
    """شبا: ارقام انگلیسی، بدون فاصله، حروف بزرگ."""
    text = normalize_digits(value)
    return "".join(text.split()).upper()


def is_valid_national_code(value):
    """کد ملی ۱۰ رقمی با بررسی رقم کنترل."""
    code = normalize_digits(value)
    if len(code) != 10 or not (code.isascii() and code.isdigit()):
        return False
    if len(set(code)) == 1:
        return False
    total = sum(int(code[i]) * (10 - i) for i in range(9))
    remainder = total % 11
    expected = remainder if remainder < 2 else 11 - remainder
    return int(code[9]) == expected


def is_valid_sheba(value):
    """شبا: IR + ۲۴ رقم و بررسی mod 97."""
    sheba = normalize_sheba(value)
    if not _SHEBA_PATTERN.match(sheba):
        return False
    rearranged = sheba[4:] + sheba[:4]
    number = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(number) % 97 == 1