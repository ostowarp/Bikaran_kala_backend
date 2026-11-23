# حروف عربی که باید به معادل فارسی تبدیل شوند
_ARABIC_TO_PERSIAN = str.maketrans(
    {
        "\u064a": "\u06cc",  # ي عربی ← ی
        "\u0649": "\u06cc",  # ى (الف مقصوره) ← ی
        "\u0643": "\u06a9",  # ك عربی ← ک
    }
)


def normalize_persian_text(value):
    """«ي/ى/ك» عربی را فارسی می‌کند و فاصله‌های اضافه را حذف می‌کند.

    نیم‌فاصله و ارقام دست‌نخورده می‌مانند. ورودی خالی (None) رشتهٔ خالی می‌دهد.
    """
    if value is None:
        return ""
    return " ".join(str(value).translate(_ARABIC_TO_PERSIAN).split())


def split_search_terms(value):
    """عبارت جستجو را نرمال می‌کند و به کلمه‌ها می‌شکند."""
    text = normalize_persian_text(value)
    return text.split(" ") if text else []