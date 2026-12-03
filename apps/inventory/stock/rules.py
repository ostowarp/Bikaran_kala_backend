import re
from decimal import Decimal, InvalidOperation

DECIMAL_PLACES = 3
MAX_QUANTITY = Decimal("999999999.999")
MAX_REASON_LENGTH = 200
MIN_PLATFORM_REASON_LENGTH = 5

_SPACES = re.compile(r"\s+")
_STEP = Decimal(1).scaleb(-DECIMAL_PLACES)


class StockRuleError(ValueError):
    """A stock rule is broken. The message is Persian and safe to show.

    Services turn it into a validation error. A plain ValueError stays a
    programming error.
    """


def clean_reason(value, *, min_length=0):
    """Trim the edges and turn any run of spaces into one space.

    Raises StockRuleError when the text is too long or shorter than min_length.
    """
    reason = _SPACES.sub(" ", str(value or "")).strip()
    if len(reason) > MAX_REASON_LENGTH:
        raise StockRuleError(f"دلیل نباید بیشتر از {MAX_REASON_LENGTH} نویسه باشد.")
    if len(reason) < min_length:
        raise StockRuleError(f"دلیل باید دست‌کم {min_length} نویسه باشد.")
    return reason


def clean_change(value, *, allows_decimal):
    """Check a signed change of quantity and return it with 3 decimal places.

    A product without a unit is sent with allows_decimal=False (whole numbers).
    """
    text = str(value).strip()
    if isinstance(value, bool) or "_" in text:
        raise StockRuleError("مقدار تغییر معتبر نیست.")
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise StockRuleError("مقدار تغییر معتبر نیست.") from None
    if not amount.is_finite():
        raise StockRuleError("مقدار تغییر معتبر نیست.")
    if amount == 0:
        raise StockRuleError("مقدار تغییر نباید صفر باشد.")
    if abs(amount) > MAX_QUANTITY:
        raise StockRuleError("مقدار تغییر بیش از حد مجاز است.")
    if amount.normalize().as_tuple().exponent < -DECIMAL_PLACES:
        raise StockRuleError(
            f"مقدار تغییر حداکثر {DECIMAL_PLACES} رقم اعشار دارد."
        )
    if not allows_decimal and amount != amount.to_integral_value():
        raise StockRuleError("برای این کالا فقط عدد صحیح مجاز است.")
    return amount.quantize(_STEP)


def validate_owner_for_warehouse(owner, warehouse):
    """owner is a Store, or None for the platform's own goods.

    Central warehouse -> any owner may keep goods there.
    Seller warehouse  -> only the goods of that same seller.
    """
    if warehouse.store_id is None:
        return
    if owner is None:
        raise StockRuleError("کالای پلتفرم فقط در انبار مرکزی نگهداری می‌شود.")
    if warehouse.store_id != owner.pk:
        raise StockRuleError(
            "کالای یک فروشگاه را نمی‌توان در انبار فروشگاه دیگر نگه داشت."
        )