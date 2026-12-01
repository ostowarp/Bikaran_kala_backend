"""افزودن، حذف و انتخاب حساب پیش‌فرض بانکی فروشنده.

شبا و نام صاحب حساب داده‌ی حساس‌اند؛ در لاگ فقط شناسه می‌آید.
"""

from django.db import transaction
from rest_framework.exceptions import NotFound, ValidationError

from apps.core.audit import log_event
from apps.sellers.models import Seller, SellerBankAccount, SellerStatus
from apps.sellers.validators import is_valid_sheba, normalize_sheba

MAX_BANK_ACCOUNTS_PER_SELLER = 5
# آخرین حساب فقط وقتی حذف می‌شود که پرونده هنوز در جریان تأیید نیست
LAST_ACCOUNT_DELETABLE_STATUSES = {SellerStatus.INCOMPLETE, SellerStatus.REJECTED}

ADDED = "seller.bank_account_added"
DELETED = "seller.bank_account_deleted"
DEFAULT_CHANGED = "seller.bank_account_default_changed"


def _meta(account, **extra):
    """فقط شناسه‌ها؛ هرگز شبا یا نام صاحب حساب."""
    return {"seller_id": account.seller_id, "account_id": account.pk, **extra}


def _clean_input(holder_name, sheba):
    errors = {}
    holder_name = " ".join((holder_name or "").split())
    if not holder_name:
        errors["holder_name"] = ["نام صاحب حساب الزامی است."]
    elif len(holder_name) > 150:
        errors["holder_name"] = ["نام صاحب حساب حداکثر ۱۵۰ حرف می‌تواند باشد."]
    sheba = normalize_sheba(sheba)
    if not is_valid_sheba(sheba):
        errors["sheba"] = ["شماره شبا معتبر نیست. نمونه: IR062960000000100324200001"]
    if errors:
        raise ValidationError(errors)
    return holder_name, sheba


def add_bank_account(*, actor, seller, holder_name, sheba):
    """حساب تازه اضافه می‌کند. اولین حساب خودکار پیش‌فرض می‌شود."""
    holder_name, sheba = _clean_input(holder_name, sheba)
    with transaction.atomic():
        # قفل فروشنده تا دو درخواست هم‌زمان از سقف رد نشوند
        Seller.objects.select_for_update().get(pk=seller.pk)
        accounts = SellerBankAccount.objects.filter(seller_id=seller.pk)
        count = accounts.count()
        if count >= MAX_BANK_ACCOUNTS_PER_SELLER:
            raise ValidationError(
                {
                    "sheba": [
                        f"هر فروشنده حداکثر {MAX_BANK_ACCOUNTS_PER_SELLER} حساب بانکی می‌تواند داشته باشد."
                    ]
                }
            )
        if accounts.filter(sheba=sheba).exists():
            raise ValidationError({"sheba": ["این شماره شبا قبلاً ثبت شده است."]})
        account = SellerBankAccount.objects.create(
            seller=seller,
            holder_name=holder_name,
            sheba=sheba,
            is_default=(count == 0),
        )
        log_event(
            action=ADDED,
            actor=actor,
            target=account,
            metadata=_meta(account, is_default=account.is_default),
        )
    return account


def _lock_account(account):
    """فروشنده و حساب را قفل می‌کند؛ اگر حساب هم‌زمان حذف شده باشد ۴۰۴ می‌دهد."""
    seller = Seller.objects.select_for_update().get(pk=account.seller_id)
    try:
        locked = SellerBankAccount.objects.select_for_update().get(
            pk=account.pk, seller_id=seller.pk
        )
    except SellerBankAccount.DoesNotExist:
        raise NotFound("حساب بانکی پیدا نشد.")
    return seller, locked


def set_default_bank_account(*, actor, account):
    """این حساب را پیش‌فرض می‌کند و پیش‌فرض قبلی را برمی‌دارد."""
    with transaction.atomic():
        _, account = _lock_account(account)
        if account.is_default:
            return account
        # اول برداشتن پیش‌فرض قبلی، چون قید دیتابیس دو پیش‌فرض را نمی‌پذیرد
        SellerBankAccount.objects.filter(
            seller_id=account.seller_id, is_default=True
        ).update(is_default=False)
        account.is_default = True
        account.save(update_fields=["is_default", "updated_at"])
        log_event(
            action=DEFAULT_CHANGED,
            actor=actor,
            target=account,
            metadata=_meta(account),
        )
    return account


def delete_bank_account(*, actor, account):
    """حساب را حذف می‌کند.

    - حساب پیش‌فرض تا وقتی حساب دیگری هست حذف نمی‌شود.
    - آخرین حساب فقط در وضعیت «ناقص» یا «ردشده» حذف می‌شود.
    """
    with transaction.atomic():
        seller, account = _lock_account(account)
        has_others = (
            SellerBankAccount.objects.filter(seller_id=seller.pk)
            .exclude(pk=account.pk)
            .exists()
        )
        if account.is_default and has_others:
            raise ValidationError(
                {
                    "account": [
                        "حساب پیش‌فرض را نمی‌توان حذف کرد. اول حساب دیگری را پیش‌فرض کنید."
                    ]
                }
            )
        if not has_others and seller.status not in LAST_ACCOUNT_DELETABLE_STATUSES:
            raise ValidationError(
                {
                    "account": [
                        "آخرین حساب بانکی را در این وضعیت نمی‌توان حذف کرد. اول حساب جدید اضافه کنید."
                    ]
                }
            )
        # لاگ قبل از حذف، چون بعد از حذف شناسه از بین می‌رود
        log_event(
            action=DELETED,
            actor=actor,
            target=account,
            metadata=_meta(account, was_default=account.is_default),
        )
        account.delete()