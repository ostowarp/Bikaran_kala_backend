"""Pure rules of a Tipax shipment. No database and no network.

The service reads the invoice and calls these functions. They compute
the weight, the size and the value of one package from the lines of one
store, build the order body for Tipax and read the answer of Tipax.
The units are a guess that Tipax has not confirmed: weight in
kilograms, size in centimeters and value in rials.
"""

import re
from decimal import ROUND_HALF_UP, Decimal
from urllib.parse import urlsplit

from apps.accounts.identifiers import normalize_phone_number

from .errors import TipaxBadResponseError

GRAMS_PER_KG = Decimal("1000")
MM_PER_CM = Decimal("10")
WEIGHT_PLACES = Decimal("0.001")
SIZE_PLACES = Decimal("0.1")
TRACKING_CODE_MAX_LENGTH = 64
CORRELATION_MAX_LENGTH = 100
CODE_PREFIX = "bk"
CALLBACK_URL_MAX_LENGTH = 500
MSG_BAD_CALLBACK = "آدرس بازگشتی تیپاکس معتبر نیست."

_MOBILE_RE = re.compile(r"09[0-9]{9}")
_COORDINATE_RE = re.compile(r"-?[0-9]{1,3}(\.[0-9]{1,12})?")


class ShipmentRuleError(Exception):
    """A rule of the shipment is broken. The message is for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


def _round(value, places):
    return value.quantize(places, rounding=ROUND_HALF_UP)


def _quantity(item):
    return Decimal(str(item["quantity"]))


def _required(item, key, label):
    value = item.get(key)
    if value is None:
        name = item.get("name") or ""
        raise ShipmentRuleError(f"{label} کالای «{name}» ثبت نشده است.")
    return Decimal(value)


def package_weight(items):
    """Total weight in kilograms, 3 places, rounded half up once."""
    grams = Decimal(0)
    for item in items:
        grams += _required(item, "weight_grams", "وزن") * _quantity(item)
    weight = _round(grams / GRAMS_PER_KG, WEIGHT_PLACES)
    if weight <= 0:
        raise ShipmentRuleError("وزن بسته باید بیشتر از صفر باشد.")
    return weight


def _height(items):
    total = Decimal(0)
    for item in items:
        value = item.get("height_mm")
        if value is None:
            return None
        total += Decimal(value) * _quantity(item)
    height = _round(total / MM_PER_CM, SIZE_PLACES)
    return height if height > 0 else None


def package_size(items):
    """Length and width are the biggest ones, height is the sum.

    The height is None when one item has no height or when the sum is
    zero after rounding.
    """
    lengths = [_required(i, "length_mm", "طول") for i in items]
    widths = [_required(i, "width_mm", "عرض") for i in items]
    return {
        "length": _round(max(lengths) / MM_PER_CM, SIZE_PLACES),
        "width": _round(max(widths) / MM_PER_CM, SIZE_PLACES),
        "height": _height(items),
    }


def package_value(items):
    """Sum of the line totals, whole rials."""
    return sum(int(item["line_total"]) for item in items)


def package_data(items):
    items = list(items)
    if not items:
        raise ShipmentRuleError("برای این فروشگاه کالایی پیدا نشد.")
    size = package_size(items)
    return {
        "weight": package_weight(items),
        "length": size["length"],
        "width": size["width"],
        "height": size["height"],
        "value": package_value(items),
    }


def secondary_trace_code(invoice_id, store_id, attempt):
    """Our own code of one attempt, like bk-12-3-1."""
    values = (
        ("invoice_id", invoice_id),
        ("store_id", store_id),
        ("attempt", attempt),
    )
    for name, value in values:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(name + " must be a positive integer")
        if value < 1:
            raise ValueError(name + " must be a positive integer")
    return f"{CODE_PREFIX}-{invoice_id}-{store_id}-{attempt}"


def pick_mobile(*candidates, label):
    """The first candidate that is a mobile number, as 09xxxxxxxxx."""
    for raw in candidates:
        mobile = normalize_phone_number(str(raw or ""))
        if _MOBILE_RE.fullmatch(mobile):
            return mobile
    raise ShipmentRuleError(f"{label} باید یک شماره موبایل معتبر باشد.")


def _coordinate(value, label, limit):
    text = "" if value is None else str(value).strip()
    if not _COORDINATE_RE.fullmatch(text) or abs(Decimal(text)) > limit:
        raise ShipmentRuleError(f"{label} معتبر نیست.")
    return text


def clean_latitude(value):
    return _coordinate(value, "عرض جغرافیایی", 90)


def clean_longitude(value):
    return _coordinate(value, "طول جغرافیایی", 180)


def _is_good_callback(text):
    if not text or len(text) > CALLBACK_URL_MAX_LENGTH:
        return False
    if not text.isascii() or re.search(r"\s", text):
        return False
    try:
        parts = urlsplit(text)
        return parts.scheme == "https" and bool(parts.hostname)
    except ValueError:
        return False


def clean_callback_url(value):
    """Return the callback url trimmed, or raise ShipmentRuleError.

    Tipax needs a public https url with a host name. Spaces and
    non ASCII characters are refused.
    """
    text = value.strip() if isinstance(value, str) else ""
    if not _is_good_callback(text):
        raise ShipmentRuleError(MSG_BAD_CALLBACK)
    return text


def _beneficiary(party):
    return {"fullName": party["name"], "mobile": party["mobile"]}


def build_order(
    *,
    trace_code,
    origin,
    destination,
    parcel,
    options,
    success_url,
    failure_url,
):
    """The body of the OmOrder call, with one package."""
    package = {
        "origin": {
            "beneficiary": _beneficiary(origin),
            "cityId": origin["city_id"],
            "fullAddress": origin["address"],
            "latitude": origin["latitude"],
            "longitude": origin["longitude"],
        },
        "destination": {
            "beneficiary": _beneficiary(destination),
            "cityId": destination["city_id"],
            "fullAddress": destination["address"],
        },
        "weight": float(parcel["weight"]),
        "packageValue": parcel["value"],
        "length": float(parcel["length"]),
        "width": float(parcel["width"]),
        "serviceId": options["service_id"],
        "paymentType": options["payment_type"],
        "pickupType": options["pickup_type"],
        "distributionType": options["distribution_type"],
        "cod": 0,
        "cashAmount": 0,
        "payInPlaceAmount": 0,
        "bubbleWrapAmount": 0,
        "glueAmount": 0,
        "salaryAmount": 0,
        "enableLabelPrivacy": False,
        "packageContentId": options["package_content_id"],
        "packType": options["pack_type"],
    }
    if parcel["height"] is not None:
        package["height"] = float(parcel["height"])
    return {
        "secondaryTraceCode": trace_code,
        "successCallbackUrl": success_url,
        "failureCallbackUrl": failure_url,
        "packages": [package],
    }


def _text_id(value):
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return ""
    return str(value).strip()


def read_register_answer(data):
    """Return (tracking_code, correlation_id) from the order answer.

    The answer must hold exactly one tracking code. Anything else is a
    bad answer, and the caller keeps the shipment pending.
    """
    if not isinstance(data, dict):
        raise TipaxBadResponseError()
    rows = data.get("trackingCodesWithTitles")
    if not isinstance(rows, list) or len(rows) != 1:
        raise TipaxBadResponseError()
    if not isinstance(rows[0], dict):
        raise TipaxBadResponseError()
    code = _text_id(rows[0].get("trackingCode"))
    if not code or len(code) > TRACKING_CODE_MAX_LENGTH:
        raise TipaxBadResponseError()
    correlation = _text_id(data.get("correlationId"))
    return code, correlation[:CORRELATION_MAX_LENGTH]