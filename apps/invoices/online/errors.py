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