from django.test import TestCase
from rest_framework.test import APIClient

from apps.access.factories import make_user
from apps.access.members.services import set_platform_role
from apps.access.models import Permission, Role
from apps.access.registry.types import PLATFORM
from apps.core.models import AuditLog

from .models import SellerStatus, SellerType
from .services import (
    register_seller,
    submit_seller_for_review,
    upsert_seller_legal_info,
)

VALID_NATIONAL_ID = "0084575948"
VALID_SHEBA = "IR062960000000100324200001"
VALID_COMPANY_ID = "14001234567"

VIEW = "platform.sellers.seller.view"
APPROVE = "platform.sellers.seller.approve"
SUSPEND = "platform.sellers.seller.suspend"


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


def make_seller(seller_type=SellerType.PERSONAL, *, with_legal_info=False):
    user = make_user()
    seller = register_seller(
        user=user,
        seller_type=seller_type,
        name="فروشنده تست",
        phone_number=user.phone_number,
    )
    if with_legal_info:
        extra = {}
        if seller_type == SellerType.BUSINESS:
            extra = {
                "company_name": "شرکت تست",
                "company_national_id": VALID_COMPANY_ID,
            }
        upsert_seller_legal_info(
            seller=seller,
            national_id=VALID_NATIONAL_ID,
            sheba=VALID_SHEBA,
            account_holder_name="علی رضایی",
            **extra,
        )
    return user, seller


class SellerLegalInfoApiTests(TestCase):
    def test_anonymous_gets_401(self):
        self.assertEqual(client_for().get("/api/v1/sellers/me/legal-info/").status_code, 401)
        self.assertEqual(client_for().post("/api/v1/sellers/me/submit/").status_code, 401)

    def test_non_seller_gets_404(self):
        user = make_user()
        self.assertEqual(
            client_for(user).get("/api/v1/sellers/me/legal-info/").status_code, 404
        )
        self.assertEqual(
            client_for(user).post("/api/v1/sellers/me/submit/").status_code, 404
        )

    def test_put_and_get_personal_legal_info(self):
        user, _ = make_seller()
        api = client_for(user)

        self.assertEqual(api.get("/api/v1/sellers/me/legal-info/").status_code, 404)
        self.assertFalse(api.get("/api/v1/sellers/me/").data["has_legal_info"])

        res = api.put(
            "/api/v1/sellers/me/legal-info/",
            {
                "national_id": VALID_NATIONAL_ID,
                "sheba": VALID_SHEBA,
                "account_holder_name": "علی رضایی",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["sheba"], VALID_SHEBA)
        self.assertTrue(api.get("/api/v1/sellers/me/").data["has_legal_info"])
        self.assertEqual(api.get("/api/v1/sellers/me/legal-info/").status_code, 200)

    def test_put_business_missing_company_returns_400(self):
        user, _ = make_seller(SellerType.BUSINESS)
        res = client_for(user).put(
            "/api/v1/sellers/me/legal-info/",
            {
                "national_id": VALID_NATIONAL_ID,
                "sheba": VALID_SHEBA,
                "account_holder_name": "شرکت تست",
            },
            format="json",
        )
        self.assertEqual(res.status_code, 400)

    def test_submit_without_legal_info_returns_400(self):
        user, _ = make_seller()
        res = client_for(user).post("/api/v1/sellers/me/submit/")
        self.assertEqual(res.status_code, 400)

    def test_submit_succeeds_and_locks_legal_info(self):
        user, _ = make_seller(with_legal_info=True)
        api = client_for(user)

        res = api.post("/api/v1/sellers/me/submit/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["status"], SellerStatus.PENDING_REVIEW)

        locked = api.put(
            "/api/v1/sellers/me/legal-info/",
            {
                "national_id": VALID_NATIONAL_ID,
                "sheba": VALID_SHEBA,
                "account_holder_name": "تغییر",
            },
            format="json",
        )
        self.assertEqual(locked.status_code, 400)


class AdminSellerApiTests(TestCase):
    def test_regular_user_gets_403_on_all_admin_endpoints(self):
        user, seller = make_seller()
        api = client_for(user)
        self.assertEqual(api.get("/api/v1/admin/sellers/").status_code, 403)
        self.assertEqual(api.get(f"/api/v1/admin/sellers/{seller.pk}/").status_code, 403)
        self.assertEqual(api.get("/api/v1/admin/sellers/99999/").status_code, 403)
        self.assertEqual(
            api.post(
                f"/api/v1/admin/sellers/{seller.pk}/status/",
                {"status": SellerStatus.ACTIVE, "reason": "x"},
                format="json",
            ).status_code,
            403,
        )

    def test_admin_list_filters_by_status_and_hides_legal_info(self):
        _, incomplete = make_seller(with_legal_info=True)
        _, pending = make_seller(with_legal_info=True)
        submit_seller_for_review(seller=pending)

        viewer = make_staff({VIEW})
        res = client_for(viewer).get(
            f"/api/v1/admin/sellers/?status={SellerStatus.PENDING_REVIEW}"
        )
        self.assertEqual(res.status_code, 200)
        rows = items(res)
        self.assertEqual([r["id"] for r in rows], [pending.pk])
        self.assertNotIn("legal_info", rows[0])
        self.assertTrue(rows[0]["has_legal_info"])
        self.assertNotEqual(incomplete.pk, pending.pk)

    def test_admin_detail_shows_legal_info(self):
        _, seller = make_seller(with_legal_info=True)
        viewer = make_staff({VIEW})
        res = client_for(viewer).get(f"/api/v1/admin/sellers/{seller.pk}/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["legal_info"]["national_id"], VALID_NATIONAL_ID)

    def test_admin_reject_and_approve_flow(self):
        seller_user, seller = make_seller(with_legal_info=True)
        submit_seller_for_review(seller=seller)
        approver = make_staff({APPROVE})
        api = client_for(approver)

        # رد بدون دلیل -> 400
        bad = api.post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.REJECTED},
            format="json",
        )
        self.assertEqual(bad.status_code, 400)

        # رد با دلیل -> 200
        rejected = api.post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.REJECTED, "reason": "اطلاعات ناقص است"},
            format="json",
        )
        self.assertEqual(rejected.status_code, 200)
        self.assertEqual(rejected.data["status"], SellerStatus.REJECTED)
        self.assertEqual(rejected.data["status_reason"], "اطلاعات ناقص است")

        # فروشنده دوباره می‌فرستد و ادمین تأیید می‌کند
        self.assertEqual(
            client_for(seller_user).post("/api/v1/sellers/me/submit/").status_code, 200
        )
        approved = api.post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.ACTIVE},
            format="json",
        )
        self.assertEqual(approved.status_code, 200)
        self.assertEqual(approved.data["status"], SellerStatus.ACTIVE)

    def test_admin_direct_activation_requires_reason(self):
        _, seller = make_seller()
        approver = make_staff({APPROVE})
        api = client_for(approver)

        no_reason = api.post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.ACTIVE},
            format="json",
        )
        self.assertEqual(no_reason.status_code, 400)

        ok = api.post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.ACTIVE, "reason": "تأیید حضوری"},
            format="json",
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(ok.data["status"], SellerStatus.ACTIVE)
        log = AuditLog.objects.filter(action="seller.status_changed").first()
        self.assertEqual(log.actor, approver)
        self.assertTrue(log.metadata["direct_activation"])

    def test_admin_suspend_and_unsuspend_flow(self):
        _, seller = make_seller()
        approver = make_staff({APPROVE})
        suspender = make_staff({SUSPEND})

        client_for(approver).post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.ACTIVE, "reason": "تأیید"},
            format="json",
        )

        # تعلیق بدون دلیل -> 400
        self.assertEqual(
            client_for(suspender)
            .post(
                f"/api/v1/admin/sellers/{seller.pk}/status/",
                {"status": SellerStatus.SUSPENDED},
                format="json",
            )
            .status_code,
            400,
        )

        # تعلیق با دلیل -> 200
        suspended = client_for(suspender).post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.SUSPENDED, "reason": "تخلف"},
            format="json",
        )
        self.assertEqual(suspended.status_code, 200)
        self.assertEqual(suspended.data["status"], SellerStatus.SUSPENDED)

        # رفع تعلیق -> 200
        reactivated = client_for(suspender).post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.ACTIVE},
            format="json",
        )
        self.assertEqual(reactivated.status_code, 200)
        self.assertEqual(reactivated.data["status"], SellerStatus.ACTIVE)

    def test_approve_only_admin_cannot_suspend_or_unsuspend(self):
        _, seller = make_seller()
        approver = make_staff({APPROVE})
        suspender = make_staff({SUSPEND})

        client_for(approver).post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.ACTIVE, "reason": "تأیید"},
            format="json",
        )
        self.assertEqual(
            client_for(approver)
            .post(
                f"/api/v1/admin/sellers/{seller.pk}/status/",
                {"status": SellerStatus.SUSPENDED, "reason": "تلاش غیرمجاز"},
                format="json",
            )
            .status_code,
            403,
        )

        # حالا تعلیق می‌شود و approver نباید بتواند رفع تعلیق کند
        client_for(suspender).post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.SUSPENDED, "reason": "تخلف"},
            format="json",
        )
        self.assertEqual(
            client_for(approver)
            .post(
                f"/api/v1/admin/sellers/{seller.pk}/status/",
                {"status": SellerStatus.ACTIVE},
                format="json",
            )
            .status_code,
            403,
        )

    def test_suspend_only_admin_cannot_approve(self):
        _, seller = make_seller(with_legal_info=True)
        submit_seller_for_review(seller=seller)
        suspender = make_staff({SUSPEND})

        self.assertEqual(
            client_for(suspender)
            .post(
                f"/api/v1/admin/sellers/{seller.pk}/status/",
                {"status": SellerStatus.ACTIVE},
                format="json",
            )
            .status_code,
            403,
        )

    def test_superuser_can_view_and_approve(self):
        _, seller = make_seller()
        admin = make_user()
        admin.is_superuser = True
        admin.save()
        api = client_for(admin)

        self.assertEqual(api.get("/api/v1/admin/sellers/").status_code, 200)
        res = api.post(
            f"/api/v1/admin/sellers/{seller.pk}/status/",
            {"status": SellerStatus.ACTIVE, "reason": "تأیید مدیر کل"},
            format="json",
        )
        self.assertEqual(res.status_code, 200)