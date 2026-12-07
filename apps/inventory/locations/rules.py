import re

MAX_CODE_LENGTH = 32

_CODE_PATTERN = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9_-]*[A-Za-z0-9])?")


class LocationRuleError(ValueError):
    """A location rule is broken. The message is Persian and safe to show."""


def clean_code(value):
    if not isinstance(value, str):
        raise LocationRuleError("کد محل باید متن باشد.")
    text = value.strip()
    if not text:
        raise LocationRuleError("کد محل را وارد کنید.")
    if len(text) > MAX_CODE_LENGTH:
        raise LocationRuleError(
            f"کد محل نباید بیشتر از {MAX_CODE_LENGTH} نویسه باشد."
        )
    if not _CODE_PATTERN.fullmatch(text):
        raise LocationRuleError(
            "کد محل باید فقط از حرف و عدد انگلیسی، خط تیره و "
            "زیرخط ساخته شود و با حرف یا عدد شروع و تمام شود."
        )
    return text.upper()


def _strip_zeros(part):
    if not part.isdigit():
        return part
    return part.lstrip("0") or "0"


def make_code_key(value):
    code = clean_code(value)
    return "-".join(_strip_zeros(part) for part in code.split("-"))


def clean_prefix(value):
    return make_code_key(value) + "-"