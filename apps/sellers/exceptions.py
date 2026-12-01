class SellerError(Exception):
    """پایه‌ی خطاهای دامنه‌ی فروشنده."""


class SellerAlreadyExistsError(SellerError):
    pass


class InvalidSellerTransitionError(SellerError):
    pass


class ReasonRequiredError(SellerError):
    pass


class LegalInfoValidationError(SellerError):
    """ورودی اطلاعات حقوقی نامعتبر است (dict از فیلد -> پیام)."""

    def __init__(self, errors):
        super().__init__("اطلاعات حقوقی معتبر نیست.")
        self.errors = errors


class LegalInfoLockedError(SellerError):
    """در این وضعیت نمی‌توان اطلاعات حقوقی را ویرایش کرد."""


class LegalInfoIncompleteError(SellerError):
    """اطلاعات حقوقی هنوز ثبت یا کامل نشده است."""


class BankAccountRequiredError(SellerError):
    """فروشنده هنوز هیچ حساب بانکی ثبت نکرده است."""