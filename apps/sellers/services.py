from django.db import IntegrityError, transaction

from .exceptions import (
    InvalidSellerTransitionError,
    ReasonRequiredError,
    SellerAlreadyExistsError,
)
from .models import Seller, SellerStatus

# از هر وضعیت به کدام وضعیت‌ها می‌شود رفت
ALLOWED_TRANSITIONS = {
    SellerStatus.INCOMPLETE: {SellerStatus.PENDING_REVIEW, SellerStatus.ACTIVE},
    SellerStatus.PENDING_REVIEW: {SellerStatus.ACTIVE, SellerStatus.REJECTED},
    SellerStatus.REJECTED: {SellerStatus.PENDING_REVIEW},
    SellerStatus.ACTIVE: {SellerStatus.SUSPENDED},
    SellerStatus.SUSPENDED: {SellerStatus.ACTIVE},
}


def _reason_is_required(old_status, new_status):
    if new_status in (SellerStatus.REJECTED, SellerStatus.SUSPENDED):
        return True
    # فعال‌سازی مستقیم قبل از تکمیل مدارک
    return old_status == SellerStatus.INCOMPLETE and new_status == SellerStatus.ACTIVE


def register_seller(*, user, seller_type, name, phone_number):
    """کاربر فعلی را فروشنده می‌کند (با وضعیت ناقص)."""
    if Seller.objects.filter(owner=user).exists():
        raise SellerAlreadyExistsError()
    try:
        with transaction.atomic():
            return Seller.objects.create(
                owner=user,
                seller_type=seller_type,
                name=name,
                phone_number=phone_number,
                status=SellerStatus.INCOMPLETE,
            )
    except IntegrityError:
        # دو درخواست هم‌زمان
        raise SellerAlreadyExistsError()


@transaction.atomic
def change_seller_status(*, seller, new_status, reason=""):
    """وضعیت فروشنده را طبق ماشین وضعیت عوض می‌کند."""
    # قفل رکورد تا دو تغییر هم‌زمان با هم تداخل نکنند
    seller = Seller.objects.select_for_update().get(pk=seller.pk)
    old_status = seller.status
    reason = (reason or "").strip()

    if new_status not in ALLOWED_TRANSITIONS.get(old_status, set()):
        raise InvalidSellerTransitionError(f"{old_status} -> {new_status}")

    if _reason_is_required(old_status, new_status) and not reason:
        raise ReasonRequiredError()

    seller.status = new_status
    seller.status_reason = reason
    seller.save(update_fields=["status", "status_reason", "updated_at"])
    return seller