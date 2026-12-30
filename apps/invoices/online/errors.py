"""Answers of the online checkout that are not a 400."""
from rest_framework import status
from rest_framework.exceptions import APIException


class PriceChanged(APIException):
    """The total of the order is not the total the buyer agreed to."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = (
        "مبلغ سفارش تغییر کرده است. سبد خرید را دوباره ببینید."
    )
    default_code = "price_changed"


class PaymentFailed(APIException):
    """The gateway did not take the money; nothing was saved."""

    status_code = status.HTTP_402_PAYMENT_REQUIRED
    default_detail = "پرداخت انجام نشد و سفارشی ثبت نشد."
    default_code = "payment_failed"


class PaymentUnavailable(APIException):
    """No payment gateway is switched on."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "پرداخت آنلاین در حال حاضر فعال نیست."
    default_code = "payment_unavailable"


class RefundFailed(APIException):
    """The gateway did not give the money back; nothing changed."""

    status_code = status.HTTP_502_BAD_GATEWAY
    default_detail = "بازگشت وجه انجام نشد و سفارش لغو نشد."
    default_code = "refund_failed"


class ShipmentStarted(APIException):
    """A Tipax parcel of the order is waiting or registered."""

    status_code = status.HTTP_409_CONFLICT
    default_detail = "ارسال این سفارش شروع شده و لغو آن ممکن نیست."
    default_code = "shipment_started"


class InvalidIdempotencyKey(APIException):
    """The Idempotency-Key header is not a valid key."""

    status_code = status.HTTP_400_BAD_REQUEST
    default_detail = (
        "Idempotency-Key باید ۸ تا ۶۴ نویسه از حروف انگلیسی، "
        "عدد، خط تیره و زیرخط باشد."
    )
    default_code = "invalid_idempotency_key"


class IdempotencyKeyReused(APIException):
    """The key was used before for another order."""

    status_code = 422
    default_detail = "این کلید قبلاً برای سفارش دیگری استفاده شده است."
    default_code = "idempotency_key_reused"