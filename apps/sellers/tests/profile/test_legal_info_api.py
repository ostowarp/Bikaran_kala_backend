from django.test import TestCase
from rest_framework.test import APIClient

from apps.access.factories import make_user
from apps.access.members.services import set_platform_role
from apps.access.models import Permission, Role
from apps.access.registry.types import PLATFORM

from apps.sellers.bank_accounts.services import add_bank_account
from apps.sellers.models import SellerStatus, SellerType
from apps.sellers.profile.services import (
    register_seller,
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
            **extra,
        )
        add_bank_account(
            actor=user,
            seller=seller,
            holder_name="علی رضایی",
            sheba=VALID_SHEBA,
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
            },
            format="json",
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.data["national_id"], VALID_NATIONAL_ID)
        self.assertNotIn("sheba", res.data)
        self.assertTrue(api.get("/api/v1/sellers/me/").data["has_legal_info"])
        self.assertEqual(api.get("/api/v1/sellers/me/legal-info/").status_code, 200)

    def test_put_business_missing_company_returns_400(self):
        user, _ = make_seller(SellerType.BUSINESS)
        res = client_for(user).put(
            "/api/v1/sellers/me/legal-info/",
            {
                "national_id": VALID_NATIONAL_ID,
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
            },
            format="json",
        )
        self.assertEqual(locked.status_code, 400)


    def test_submit_without_bank_account_returns_400(self):
        user, seller = make_seller()
        upsert_seller_legal_info(seller=seller, national_id=VALID_NATIONAL_ID)
        res = client_for(user).post("/api/v1/sellers/me/submit/")
        self.assertEqual(res.status_code, 400)
        self.assertIn("bank_account", res.data["error"]["details"])