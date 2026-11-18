class SellerError(Exception):
    """پایه‌ی خطاهای دامنه‌ی فروشنده."""


class SellerAlreadyExistsError(SellerError):
    pass


class InvalidSellerTransitionError(SellerError):
    pass


class ReasonRequiredError(SellerError):
    pass