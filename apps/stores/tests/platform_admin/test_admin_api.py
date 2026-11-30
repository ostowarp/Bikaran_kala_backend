from django.test import TestCase
from rest_framework.test import APIClient

from apps.access.factories import make_user
from apps.access.members.services import set_platform_role
from apps.access.models import Permission, Role
from apps.access.registry.types import PLATFORM
from apps.core.models import AuditLog
from apps.sellers.models import SellerStatus, SellerType
from apps.sellers.platform_admin.services import change_seller_status
from apps.sellers.profile.services import register_seller

from apps.stores.models import StoreStatus
from apps.stores.profile.services import create_store

VIEW = "platform.sellers.store.view"
APPROVE = "platform.sellers.store.approve"
SUSPEND = "platform.sellers.store.suspend"


def items(response):
    data = response.data
    return data["results"] if isinstance(data, dict) else data


def client_for(user=None):
    client = APIClient()
    if user is not None:
        client.force_authenticate(user)
    return client


def make_staff(codes):
    user = make_user()
    role = Role.objects.create(scope=PLATFORM, name=f"staff-{user.pk}", is_system=False)
    perms = list(Permission.objects.filter(code__in=codes))
    assert len(perms) == len(codes)
    role.permissions.set(perms)
    set_platform_role(user=user, role=role)
    return user


def make_owner_and_store(*, activate_seller=True, name="فروشگاه تست"):
    owner = make_user()
    seller = register_seller(
        user=owner,
        seller_type=SellerType.PERSONAL,
        name="فروشنده تست",
        phone_number=owner.phone_number,
    )
    if activate_seller:
        change_seller_status(
            seller=seller, new_status=SellerStatus.ACTIVE, reason="تأیید برای تست"
        )
    store = create_store(user=owner, name=name, phone_number=owner.phone_number)
    return owner, store


def make_second_store(owner, name="فروشگاه دوم"):
    return create_store(user=owner, name=name, phone_number=owner.phone_number)


def status_url(store):
    return f"/api/v1/admin/stores/{store.pk}/status/"


def post_status(user, store, status, reason=""):
    body = {"status": status}
    if reason:
        body["reason"] = reason
    return client_for(user).post(status_url(store), body, format="json")


class AdminStoreApiTests(TestCase):
    def test_anonymous_gets_401(self):
        self.assertEqual(client_for().get("/api/v1/admin/stores/").status_code, 401)

    def test_regular_user_and_store_owner_get_403_everywhere(self):
        owner, store = make_owner_and_store()
        api = client_for(owner)
        self.assertEqual(api.get("/api/v1/admin/stores/").status_code, 403)
        self.assertEqual(api.get(f"/api/v1/admin/stores/{store.pk}/").status_code, 403)
        self.assertEqual(api.get("/api/v1/admin/stores/99999/").status_code, 403)
        self.assertEqual(
            post_status(owner, store, StoreStatus.ACTIVE).status_code, 403
        )

    def test_list_filters_by_status_and_shows_seller_info(self):
        owner, pending_store = make_owner_and_store()
        active_store = make_second_store(owner)
        viewer_and_approver = make_staff({VIEW, APPROVE})
        post_status(viewer_and_approver, active_store, StoreStatus.ACTIVE)

        api = client_for(viewer_and_approver)
        res = api.get(f"/api/v1/admin/stores/?status={StoreStatus.PENDING}")
        self.assertEqual(res.status_code, 200)
        rows = items(res)
        self.assertEqual([r["id"] for r in rows], [pending_store.pk])
        self.assertEqual(rows[0]["seller_name"], "فروشنده تست")
        self.assertEqual(rows[0]["seller_status"], SellerStatus.ACTIVE)

        everything = items(api.get("/api/v1/admin/stores/"))
        self.assertEqual(len(everything), 2)

    def test_detail_and_404_for_missing_store(self):
        owner, store = make_owner_and_store()
        owner.first_name = "علی"
        owner.last_name = "رضایی"
        owner.save()
        viewer = make_staff({VIEW})
        api = client_for(viewer)

        res = api.get(f"/api/v1/admin/stores/{store.pk}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["owner_name"], "علی رضایی")
        self.assertEqual(res.data["owner_id"], owner.pk)
        self.assertIn("address", res.data)

        self.assertEqual(api.get("/api/v1/admin/stores/99999/").status_code, 404)

    def test_approve_pending_store_and_log_actor(self):
        _, store = make_owner_and_store()
        approver = make_staff({APPROVE})
        res = post_status(approver, store, StoreStatus.ACTIVE)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], StoreStatus.ACTIVE)
        log = AuditLog.objects.get(action="store.status_changed")
        self.assertEqual(log.actor, approver)
        self.assertEqual(log.store_id, store.pk)

    def test_approve_blocked_when_seller_not_active(self):
        _, store = make_owner_and_store(activate_seller=False)
        approver = make_staff({APPROVE})
        res = post_status(approver, store, StoreStatus.ACTIVE)
        self.assertEqual(res.status_code, 400)
        store.refresh_from_db()
        self.assertEqual(store.status, StoreStatus.PENDING)

    def test_reject_requires_reason(self):
        _, store = make_owner_and_store()
        approver = make_staff({APPROVE})
        self.assertEqual(
            post_status(approver, store, StoreStatus.SUSPENDED).status_code, 400
        )
        res = post_status(approver, store, StoreStatus.SUSPENDED, "نام نامناسب")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], StoreStatus.SUSPENDED)
        self.assertEqual(res.data["status_reason"], "نام نامناسب")

    def test_approve_only_staff_can_reject_but_not_suspend_or_unsuspend(self):
        owner, rejected_store = make_owner_and_store()
        active_store = make_second_store(owner)
        approver = make_staff({APPROVE})

        post_status(approver, rejected_store, StoreStatus.SUSPENDED, "رد")
        self.assertEqual(
            post_status(approver, rejected_store, StoreStatus.ACTIVE).status_code, 403
        )

        post_status(approver, active_store, StoreStatus.ACTIVE)
        self.assertEqual(
            post_status(
                approver, active_store, StoreStatus.SUSPENDED, "تلاش غیرمجاز"
            ).status_code,
            403,
        )

    def test_suspend_only_staff_cannot_approve(self):
        _, store = make_owner_and_store()
        suspender = make_staff({SUSPEND})
        self.assertEqual(
            post_status(suspender, store, StoreStatus.ACTIVE).status_code, 403
        )

    def test_suspender_can_suspend_and_unsuspend(self):
        _, store = make_owner_and_store()
        approver = make_staff({APPROVE})
        suspender = make_staff({SUSPEND})
        post_status(approver, store, StoreStatus.ACTIVE)

        self.assertEqual(
            post_status(suspender, store, StoreStatus.SUSPENDED).status_code, 400
        )
        suspended = post_status(suspender, store, StoreStatus.SUSPENDED, "تخلف")
        self.assertEqual(suspended.status_code, 200)
        self.assertEqual(suspended.data["status"], StoreStatus.SUSPENDED)

        back = post_status(suspender, store, StoreStatus.ACTIVE)
        self.assertEqual(back.status_code, 200)
        self.assertEqual(back.data["status"], StoreStatus.ACTIVE)

    def test_invalid_transition_returns_400(self):
        _, store = make_owner_and_store()
        approver = make_staff({APPROVE})
        post_status(approver, store, StoreStatus.ACTIVE)
        res = post_status(approver, store, StoreStatus.ACTIVE)
        self.assertEqual(res.status_code, 400)

    def test_view_only_staff_cannot_change_status(self):
        _, store = make_owner_and_store()
        viewer = make_staff({VIEW})
        self.assertEqual(
            post_status(viewer, store, StoreStatus.ACTIVE).status_code, 403
        )

    def test_superuser_can_view_and_approve(self):
        _, store = make_owner_and_store()
        admin = make_user()
        admin.is_superuser = True
        admin.save()
        self.assertEqual(client_for(admin).get("/api/v1/admin/stores/").status_code, 200)
        res = post_status(admin, store, StoreStatus.ACTIVE)
        self.assertEqual(res.status_code, 200)

    def test_status_change_on_missing_store_returns_404(self):
        approver = make_staff({APPROVE})
        res = client_for(approver).post(
            "/api/v1/admin/stores/99999/status/",
            {"status": StoreStatus.ACTIVE},
            format="json",
        )
        self.assertEqual(res.status_code, 404)
