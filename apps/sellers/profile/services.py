from django.db import IntegrityError, transaction

from apps.core.audit import log_event
from apps.sellers.exceptions import (
    LegalInfoIncompleteError,
    LegalInfoLockedError,
    LegalInfoValidationError,
    SellerAlreadyExistsError,
)
from apps.sellers.models import Seller, SellerLegalInfo, SellerStatus, SellerType
from apps.sellers.platform_admin.services import change_seller_status
from apps.sellers.validators import (
    is_valid_national_code,
    is_valid_sheba,
    normalize_digits,
    normalize_sheba,
)


EDITABLE_LEGAL_INFO_STATUSES = {SellerStatus.INCOMPLETE, SellerStatus.REJECTED}



def _clean_text(value):
    return value.strip() if isinstance(value, str) else ""


def _validate_legal_info(
    *,
    seller_type,
    national_id,
    sheba,
    account_holder_name,
    company_name="",
    company_national_id="",
    registration_number="",
    economic_code="",
):
    errors = {}

    clean_national_id = normalize_digits(national_id)
    if not is_valid_national_code(clean_national_id):
        errors["national_id"] = ["کد ملی معتبر نیست."]

    clean_sheba = normalize_sheba(sheba)
    if not is_valid_sheba(clean_sheba):
        errors["sheba"] = ["شماره شبا معتبر نیست. نمونه: IR062960000000100324200001"]

    clean_holder = _clean_text(account_holder_name)
    if not clean_holder:
        errors["account_holder_name"] = ["نام صاحب حساب الزامی است."]

    clean_company = _clean_text(company_name)
    clean_company_id = normalize_digits(company_national_id)
    clean_reg = _clean_text(registration_number)
    clean_eco = normalize_digits(economic_code)

    if seller_type == SellerType.BUSINESS:
        if not clean_company:
            errors["company_name"] = ["نام شرکت برای فروشنده حقوقی الزامی است."]
        if len(clean_company_id) != 11 or not (
            clean_company_id.isascii() and clean_company_id.isdigit()
        ):
            errors["company_national_id"] = ["شناسه ملی شرکت باید ۱۱ رقم باشد."]
    else:
        # برای فروشنده‌ی حقیقی فیلدهای شرکت ذخیره نمی‌شوند
        clean_company = ""
        clean_company_id = ""
        clean_reg = ""
        clean_eco = ""

    if errors:
        raise LegalInfoValidationError(errors)

    return {
        "national_id": clean_national_id,
        "sheba": clean_sheba,
        "account_holder_name": clean_holder,
        "company_name": clean_company,
        "company_national_id": clean_company_id,
        "registration_number": clean_reg,
        "economic_code": clean_eco,
    }


def register_seller(*, user, seller_type, name, phone_number):
    """کاربر فعلی را فروشنده می‌کند (با وضعیت ناقص)."""
    if Seller.objects.filter(owner=user).exists():
        raise SellerAlreadyExistsError()
    try:
        with transaction.atomic():
            seller = Seller.objects.create(
                owner=user,
                seller_type=seller_type,
                name=name,
                phone_number=phone_number,
                status=SellerStatus.INCOMPLETE,
            )
            log_event(
                action="seller.registered",
                actor=user,
                target=seller,
                metadata={"seller_type": seller_type},
            )
            return seller
    except IntegrityError:
        # دو درخواست هم‌زمان
        raise SellerAlreadyExistsError()


@transaction.atomic
def upsert_seller_legal_info(
    *,
    seller,
    national_id,
    sheba,
    account_holder_name,
    company_name="",
    company_national_id="",
    registration_number="",
    economic_code="",
    actor=None,
):
    """ثبت یا ویرایش اطلاعات حقوقی (فقط در وضعیت ناقص یا ردشده)."""
    seller = Seller.objects.select_for_update().get(pk=seller.pk)
    if seller.status not in EDITABLE_LEGAL_INFO_STATUSES:
        raise LegalInfoLockedError()

    cleaned = _validate_legal_info(
        seller_type=seller.seller_type,
        national_id=national_id,
        sheba=sheba,
        account_holder_name=account_holder_name,
        company_name=company_name,
        company_national_id=company_national_id,
        registration_number=registration_number,
        economic_code=economic_code,
    )

    legal_info, created = SellerLegalInfo.objects.update_or_create(
        seller=seller,
        defaults=cleaned,
    )
    log_event(
        action="seller.legal_info_saved",
        actor=actor or seller.owner,
        target=seller,
        metadata={"created": created, "seller_type": seller.seller_type},
    )
    return legal_info


@transaction.atomic
def submit_seller_for_review(*, seller, actor=None):
    """ارسال پرونده‌ی فروشنده برای بررسی ادمین."""
    seller = Seller.objects.select_for_update().get(pk=seller.pk)
    if not SellerLegalInfo.objects.filter(seller=seller).exists():
        raise LegalInfoIncompleteError()

    return change_seller_status(
        seller=seller,
        new_status=SellerStatus.PENDING_REVIEW,
        actor=actor or seller.owner,
    )