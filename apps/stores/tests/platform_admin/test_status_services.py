from django.test import TestCase

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.sellers.models import SellerStatus, SellerType
from apps.sellers.platform_admin.services import change_seller_status
from apps.sellers.profile.services import register_seller

from apps.stores.exceptions import (
    InvalidStoreTransitionError,
    SellerNotActiveError,
    StoreReasonRequiredError,
)
from apps.stores.models import StoreStatus
from apps.stores.platform_admin.services import change_store_status
from apps.stores.profile.services import create_store


def make_seller_and_store(*, activate_seller=True):
    owner = make_user()
    seller = register_seller(
        user=owner,
        seller_type=SellerType.PERSONAL,
        name="فروشنده تست",
        phone_number=owner.phone_number,
    )
    if activate_seller:
        change_seller_status(
            seller=seller,
            new_status=SellerStatus.ACTIVE,
            reason="تأیید برای تست",
        )
    store = create_store(
        user=owner,
        name="فروشگاه تست",
        phone_number=owner.phone_number,
    )
    return owner, seller, store


class StoreStatusServiceTests(TestCase):
    def test_create_store_logs_audit_event(self):
        owner, _, store = make_seller_and_store()
        log = AuditLog.objects.filter(action="store.created", store_id=store.pk).get()
        self.assertEqual(log.actor, owner)
        self.assertEqual(log.target_id, str(store.pk))

    def test_approve_pending_store_when_seller_active(self):
        _, _, store = make_seller_and_store(activate_seller=True)
        admin = make_user()
        updated = change_store_status(
            store=store, new_status=StoreStatus.ACTIVE, actor=admin
        )
        self.assertEqual(updated.status, StoreStatus.ACTIVE)
        self.assertEqual(updated.status_reason, "")

        log = AuditLog.objects.filter(action="store.status_changed").get()
        self.assertEqual(log.actor, admin)
        self.assertEqual(log.store_id, store.pk)
        self.assertEqual(
            log.metadata,
            {"old_status": StoreStatus.PENDING, "new_status": StoreStatus.ACTIVE},
        )

    def test_cannot_activate_store_when_seller_not_active(self):
        _, _, store = make_seller_and_store(activate_seller=False)
        with self.assertRaises(SellerNotActiveError):
            change_store_status(store=store, new_status=StoreStatus.ACTIVE)
        store.refresh_from_db()
        self.assertEqual(store.status, StoreStatus.PENDING)

    def test_suspend_pending_store_requires_reason(self):
        _, _, store = make_seller_and_store(activate_seller=False)
        with self.assertRaises(StoreReasonRequiredError):
            change_store_status(store=store, new_status=StoreStatus.SUSPENDED)

        updated = change_store_status(
            store=store,
            new_status=StoreStatus.SUSPENDED,
            reason="نام فروشگاه غیرمجاز است",
        )
        self.assertEqual(updated.status, StoreStatus.SUSPENDED)
        self.assertEqual(updated.status_reason, "نام فروشگاه غیرمجاز است")

    def test_suspend_active_store_requires_reason_and_logs(self):
        _, _, store = make_seller_and_store(activate_seller=True)
        admin = make_user()
        change_store_status(store=store, new_status=StoreStatus.ACTIVE, actor=admin)

        with self.assertRaises(StoreReasonRequiredError):
            change_store_status(
                store=store, new_status=StoreStatus.SUSPENDED, reason="   ", actor=admin
            )

        suspended = change_store_status(
            store=store,
            new_status=StoreStatus.SUSPENDED,
            reason="گزارش تخلف",
            actor=admin,
        )
        self.assertEqual(suspended.status, StoreStatus.SUSPENDED)
        log = AuditLog.objects.filter(action="store.status_changed").first()
        self.assertEqual(log.metadata["reason"], "گزارش تخلف")

    def test_unsuspend_store_when_seller_active(self):
        _, _, store = make_seller_and_store(activate_seller=True)
        change_store_status(store=store, new_status=StoreStatus.ACTIVE)
        change_store_status(
            store=store, new_status=StoreStatus.SUSPENDED, reason="بررسی موقت"
        )
        reactivated = change_store_status(store=store, new_status=StoreStatus.ACTIVE)
        self.assertEqual(reactivated.status, StoreStatus.ACTIVE)
        self.assertEqual(reactivated.status_reason, "")

    def test_cannot_unsuspend_store_when_seller_suspended(self):
        _, seller, store = make_seller_and_store(activate_seller=True)
        change_store_status(store=store, new_status=StoreStatus.ACTIVE)
        change_store_status(
            store=store, new_status=StoreStatus.SUSPENDED, reason="بررسی"
        )
        change_seller_status(
            seller=seller, new_status=SellerStatus.SUSPENDED, reason="تعلیق فروشنده"
        )
        with self.assertRaises(SellerNotActiveError):
            change_store_status(store=store, new_status=StoreStatus.ACTIVE)

    def test_invalid_transitions_rejected(self):
        _, _, store = make_seller_and_store(activate_seller=True)
        with self.assertRaises(InvalidStoreTransitionError):
            change_store_status(store=store, new_status=StoreStatus.PENDING)

        change_store_status(store=store, new_status=StoreStatus.ACTIVE)
        with self.assertRaises(InvalidStoreTransitionError):
            change_store_status(store=store, new_status=StoreStatus.PENDING)
        with self.assertRaises(InvalidStoreTransitionError):
            change_store_status(store=store, new_status=StoreStatus.ACTIVE)

        change_store_status(
            store=store, new_status=StoreStatus.SUSPENDED, reason="تست"
        )
        with self.assertRaises(InvalidStoreTransitionError):
            change_store_status(store=store, new_status=StoreStatus.PENDING)

    def test_failed_transition_logs_nothing(self):
        _, _, store = make_seller_and_store(activate_seller=False)
        with self.assertRaises(SellerNotActiveError):
            change_store_status(store=store, new_status=StoreStatus.ACTIVE)
        self.assertEqual(
            AuditLog.objects.filter(action="store.status_changed").count(), 0
        )
