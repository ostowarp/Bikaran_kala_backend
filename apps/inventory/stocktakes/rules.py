from apps.inventory.transfers.rules import (
    MIN_REASON_LENGTH,
    TransferRuleError,
    clean_quantity,
    clean_text,
)

MAX_PARTIAL_LINES = 500

KINDS = frozenset({"full", "partial"})

ALLOWED_TRANSITIONS = {
    "counting": frozenset({"submitted", "cancelled"}),
    "submitted": frozenset({"applied", "rejected", "cancelled"}),
    "applied": frozenset(),
    "rejected": frozenset(),
    "cancelled": frozenset(),
}


class StocktakeRuleError(ValueError):
    """A stocktake rule is broken. The message is Persian and safe to show."""


def _clean_text(value, **kwargs):
    try:
        return clean_text(value, **kwargs)
    except TransferRuleError as exc:
        raise StocktakeRuleError(str(exc)) from None


def clean_note(value):
    return _clean_text(value, label="یادداشت")


def clean_rejection_reason(value):
    return _clean_text(value, label="دلیل رد", min_length=MIN_REASON_LENGTH)


def clean_line_note(value, *, has_discrepancy):
    """A line that differs from the system needs a note of 5+ characters."""
    min_length = MIN_REASON_LENGTH if has_discrepancy else 0
    return _clean_text(value, label="یادداشت ردیف", min_length=min_length)


def clean_counted_quantity(value, *, allows_decimal):
    """0 is a real count ("nothing found"); an empty value is not a count."""
    try:
        return clean_quantity(value, allows_decimal=allows_decimal, allow_zero=True)
    except TransferRuleError as exc:
        raise StocktakeRuleError(str(exc)) from None


def has_discrepancy(expected, counted):
    return counted is not None and counted != expected


def validate_line_count(kind, count):
    """A count needs 1+ lines; only a partial count has an upper limit."""
    if kind not in KINDS:
        raise ValueError(f"Unsupported stocktake kind: {kind}")
    if count < 1:
        raise StocktakeRuleError("انبارگردانی باید دست‌کم یک ردیف داشته باشد.")
    if kind == "partial" and count > MAX_PARTIAL_LINES:
        raise StocktakeRuleError(
            f"انبارگردانی جزئی حداکثر {MAX_PARTIAL_LINES} ردیف دارد."
        )


def validate_unique_lines(keys):
    """keys are (variant_id, owner_id) pairs; owner_id is None for the platform."""
    keys = list(keys)
    if len(set(keys)) != len(keys):
        raise StocktakeRuleError("کالای تکراری در یک انبارگردانی مجاز نیست.")


def validate_ready_to_submit(uncounted_count):
    if uncounted_count > 0:
        raise StocktakeRuleError(
            f"{uncounted_count} ردیف هنوز شمارش نشده است."
        )


def validate_editable(status):
    if status != "counting":
        raise StocktakeRuleError("فقط انبارگردانی در حال شمارش قابل ویرایش است.")


def validate_transition(current_status, target_status):
    if current_status not in ALLOWED_TRANSITIONS:
        raise ValueError(f"Unknown stocktake status: {current_status}")
    if target_status not in ALLOWED_TRANSITIONS[current_status]:
        raise StocktakeRuleError("تغییر وضعیت انبارگردانی در این مرحله مجاز نیست.")


def is_stale(
    *, expected_quantity, expected_last_movement_id,
    current_quantity, current_last_movement_id,
):
    """True when the stock moved after the snapshot was taken.

    The last movement id is compared too, because the quantity alone cannot
    see 10 -> 9 -> 10.
    """
    return (
        expected_quantity != current_quantity
        or expected_last_movement_id != current_last_movement_id
    )