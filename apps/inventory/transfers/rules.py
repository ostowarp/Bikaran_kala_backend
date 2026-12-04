import re
from decimal import Decimal, InvalidOperation

from apps.inventory.stock.rules import DECIMAL_PLACES, MAX_QUANTITY

MAX_TEXT_LENGTH = 200
MIN_REASON_LENGTH = 5
MAX_LINES = 100

INSTANT_KINDS = frozenset({"seller_internal", "platform_internal"})
WORKFLOW_KINDS = frozenset({"seller_to_platform", "return_to_seller"})

ALLOWED_TRANSITIONS = {
    "requested": frozenset({"approved", "rejected", "cancelled"}),
    "approved": frozenset({"shipped"}),
    "shipped": frozenset({"received"}),
    "received": frozenset(),
    "rejected": frozenset(),
    "cancelled": frozenset(),
}

_SPACES = re.compile(r"\s+")
_STEP = Decimal(1).scaleb(-DECIMAL_PLACES)


class TransferRuleError(ValueError):
    """A transfer rule is broken. The message is Persian and safe to show."""


def is_instant_kind(kind):
    return kind in INSTANT_KINDS


def clean_text(value, *, label="متن", min_length=0, max_length=MAX_TEXT_LENGTH):
    """Trim edges and collapse internal whitespace runs to a single space."""
    text = _SPACES.sub(" ", str(value or "")).strip()
    if len(text) > max_length:
        raise TransferRuleError(f"{label} نباید بیشتر از {max_length} نویسه باشد.")
    if len(text) < min_length:
        raise TransferRuleError(f"{label} باید دست‌کم {min_length} نویسه باشد.")
    return text


def clean_discrepancy_note(value, *, has_discrepancy):
    """Discrepancy note is required (>= 5 chars) when received != sent."""
    min_length = MIN_REASON_LENGTH if has_discrepancy else 0
    return clean_text(value, label="یادداشت اختلاف", min_length=min_length)


def clean_quantity(value, *, allows_decimal, allow_zero=False):
    """Validate a transfer quantity and return it quantized to 3 decimals."""
    text = str(value).strip()
    if isinstance(value, bool) or "_" in text:
        raise TransferRuleError("تعداد معتبر نیست.")
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise TransferRuleError("تعداد معتبر نیست.") from None
    if not amount.is_finite():
        raise TransferRuleError("تعداد معتبر نیست.")
    if allow_zero:
        if amount < 0:
            raise TransferRuleError("تعداد نباید منفی باشد.")
    elif amount <= 0:
        raise TransferRuleError("تعداد باید بیشتر از صفر باشد.")
    if amount > MAX_QUANTITY:
        raise TransferRuleError("تعداد بیش از حد مجاز است.")
    if amount.normalize().as_tuple().exponent < -DECIMAL_PLACES:
        raise TransferRuleError(
            f"تعداد حداکثر {DECIMAL_PLACES} رقم اعشار دارد."
        )
    if not allows_decimal and amount != amount.to_integral_value():
        raise TransferRuleError("برای این کالا فقط عدد صحیح مجاز است.")
    return amount.quantize(_STEP)


def validate_received_quantity(received, sent):
    """Received quantity must lie between 0 and sent quantity (inclusive)."""
    if received < 0:
        raise TransferRuleError("تعداد دریافتی نباید منفی باشد.")
    if received > sent:
        raise TransferRuleError(
            "تعداد دریافتی نمی‌تواند بیشتر از تعداد ارسالی باشد."
        )


def validate_line_count(count):
    if count < 1:
        raise TransferRuleError("انتقال باید دست‌کم یک ردیف کالا داشته باشد.")
    if count > MAX_LINES:
        raise TransferRuleError(f"هر انتقال حداکثر {MAX_LINES} ردیف کالا دارد.")


def validate_unique_variants(variant_ids):
    if len(set(variant_ids)) != len(variant_ids):
        raise TransferRuleError("واریانت تکراری در یک انتقال مجاز نیست.")


def validate_warehouses_for_kind(kind, from_warehouse, to_warehouse, owner):
    """Check source, destination, and owner match the transfer kind."""
    if from_warehouse.pk == to_warehouse.pk:
        raise TransferRuleError("انبار مبدأ و مقصد نباید یکسان باشند.")
    if kind == "seller_internal":
        if owner is None:
            raise TransferRuleError("مالک کالا برای انتقال داخلی فروشنده الزامی است.")
        if from_warehouse.store_id != owner.pk or to_warehouse.store_id != owner.pk:
            raise TransferRuleError(
                "هر دو انبار باید متعلق به همین فروشگاه باشند."
            )
        return
    if kind == "platform_internal":
        if owner is not None:
            raise TransferRuleError(
                "در انتقال داخلی پلتفرم مالک کالا باید خالی باشد."
            )
        if from_warehouse.store_id is not None or to_warehouse.store_id is not None:
            raise TransferRuleError(
                "در انتقال داخلی پلتفرم هر دو انبار باید مرکزی باشند."
            )
        return
    if kind == "seller_to_platform":
        if owner is None:
            raise TransferRuleError("مالک کالا برای ارسال به انبار مرکزی الزامی است.")
        if from_warehouse.store_id != owner.pk:
            raise TransferRuleError("انبار مبدأ باید متعلق به همین فروشگاه باشد.")
        if to_warehouse.store_id is not None:
            raise TransferRuleError("انبار مقصد باید انبار مرکزی باشد.")
        return
    if kind == "return_to_seller":
        if owner is None:
            raise TransferRuleError("مالک کالا برای برگشت کالا الزامی است.")
        if from_warehouse.store_id is not None:
            raise TransferRuleError("انبار مبدأ باید انبار مرکزی باشد.")
        if to_warehouse.store_id != owner.pk:
            raise TransferRuleError("انبار مقصد باید متعلق به همین فروشگاه باشد.")
        return
    raise ValueError(f"Unsupported transfer kind: {kind}")


def validate_transition(current_status, target_status):
    """Allow only valid workflow transitions."""
    if current_status not in ALLOWED_TRANSITIONS:
        raise ValueError(f"Unknown transfer status: {current_status}")
    if target_status not in ALLOWED_TRANSITIONS[current_status]:
        raise TransferRuleError("تغییر وضعیت انتقال در این مرحله مجاز نیست.")


SELLER = "seller"
PLATFORM = "platform"

ACTION_SIDES = {
    "seller_to_platform": {
        "approve": PLATFORM,
        "reject": PLATFORM,
        "cancel": SELLER,
        "ship": SELLER,
        "receive": PLATFORM,
    },
    "return_to_seller": {
        "approve": PLATFORM,
        "reject": PLATFORM,
        "cancel": SELLER,
        "ship": PLATFORM,
        "receive": SELLER,
    },
}

ACTION_TARGETS = {
    "approve": "approved",
    "reject": "rejected",
    "cancel": "cancelled",
    "ship": "shipped",
    "receive": "received",
}


def target_status(action):
    """The status an action leads to. An unknown action is a programming error."""
    try:
        return ACTION_TARGETS[action]
    except KeyError:
        raise ValueError(f"Unknown transfer action: {action}") from None


def validate_actor_side(kind, action, side):
    """Check that this side (seller or platform) may do this step."""
    if side not in (SELLER, PLATFORM):
        raise ValueError(f"Unknown actor side: {side}")
    sides = ACTION_SIDES.get(kind)
    if sides is None or action not in sides:
        raise ValueError(f"No action {action} for transfer kind {kind}")
    if sides[action] != side:
        raise TransferRuleError("این مرحله را باید طرف دیگر انتقال انجام دهد.")