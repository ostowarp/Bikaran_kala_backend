from django.db import transaction

from apps.core.audit import log_event
from apps.sellers.models import SellerStatus
from apps.stores.exceptions import (
    InvalidStoreTransitionError,
    SellerNotActiveError,
    StoreReasonRequiredError,
)
from apps.stores.models import Store, StoreStatus


# از هر وضعیت به کدام وضعیت‌ها می‌شود رفت
ALLOWED_STORE_TRANSITIONS = {
    StoreStatus.PENDING: {StoreStatus.ACTIVE, StoreStatus.SUSPENDED},
    StoreStatus.ACTIVE: {StoreStatus.SUSPENDED},
    StoreStatus.SUSPENDED: {StoreStatus.ACTIVE},
}


@transaction.atomic
def change_store_status(*, store, new_status, reason="", actor=None):
    """تغییر وضعیت فروشگاه توسط ادمین طبق ماشین وضعیت."""
    store = (
        Store.objects.select_for_update()
        .select_related("seller")
        .get(pk=store.pk)
    )
    old_status = store.status
    reason = (reason or "").strip()

    if new_status not in ALLOWED_STORE_TRANSITIONS.get(old_status, set()):
        raise InvalidStoreTransitionError(f"{old_status} -> {new_status}")

    if new_status == StoreStatus.ACTIVE and store.seller.status != SellerStatus.ACTIVE:
        raise SellerNotActiveError()

    if new_status == StoreStatus.SUSPENDED and not reason:
        raise StoreReasonRequiredError()

    store.status = new_status
    store.status_reason = reason
    store.save(update_fields=["status", "status_reason", "updated_at"])

    metadata = {"old_status": old_status, "new_status": new_status}
    if reason:
        metadata["reason"] = reason

    log_event(
        action="store.status_changed",
        actor=actor,
        store=store,
        target=store,
        metadata=metadata,
    )
    return store
