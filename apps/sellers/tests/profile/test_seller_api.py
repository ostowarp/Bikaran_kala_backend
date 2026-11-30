from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.sellers.platform_admin import services
from apps.sellers.exceptions import InvalidSellerTransitionError, ReasonRequiredError
from apps.sellers.models import Seller, SellerStatus, SellerType

PASSWORD = "Str0ng-pass-123"
REGISTER_URL = "/api/v1/sellers/register/"
ME_URL = "/api/v1/sellers/me/"
VALID = {
    "seller_type": "personal",
    "name": "کارگاه گل‌دوزی نگار",
    "phone_number": "09121234567",
}


def make_user(phone):
    return User.objects.create_user(phone_number=phone, password=PASSWORD)


def make_seller(user, status=SellerStatus.INCOMPLETE):
    return Seller.objects.create(
        owner=user,
        seller_type=SellerType.PERSONAL,
        name="تست",
        phone_number="09121234567",
        status=status,
    )


class SellerAPITests(TestCase):
    def setUp(self):
        self.user = make_user("09120000001")
        self.client = APIClient()

    def login(self, user=None):
        self.client.force_authenticate(user=user or self.user)

    def test_register_requires_login(self):
        r = self.client.post(REGISTER_URL, VALID, format="json")
        self.assertEqual(r.status_code, 401)
        self.assertEqual(r.json()["error"]["code"], "not_authenticated")

    def test_register_success(self):
        self.login()
        r = self.client.post(REGISTER_URL, VALID, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["status"], "incomplete")
        seller = Seller.objects.get(owner=self.user)
        self.assertEqual(seller.phone_number, "09121234567")
        self.assertEqual(seller.seller_type, "personal")

    def test_register_twice_is_rejected(self):
        self.login()
        self.client.post(REGISTER_URL, VALID, format="json")
        r = self.client.post(REGISTER_URL, VALID, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "validation_error")
        self.assertEqual(Seller.objects.filter(owner=self.user).count(), 1)

    def test_register_invalid_seller_type(self):
        self.login()
        r = self.client.post(REGISTER_URL, {**VALID, "seller_type": "x"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Seller.objects.count(), 0)

    def test_register_invalid_phone(self):
        self.login()
        r = self.client.post(REGISTER_URL, {**VALID, "phone_number": "12345"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(Seller.objects.count(), 0)

    def test_register_missing_name(self):
        self.login()
        data = {k: v for k, v in VALID.items() if k != "name"}
        r = self.client.post(REGISTER_URL, data, format="json")
        self.assertEqual(r.status_code, 400)

    def test_client_cannot_set_status(self):
        self.login()
        r = self.client.post(REGISTER_URL, {**VALID, "status": "active"}, format="json")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(Seller.objects.get(owner=self.user).status, "incomplete")

    def test_me_without_seller_is_404(self):
        self.login()
        r = self.client.get(ME_URL)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")

    def test_me_returns_only_own_seller(self):
        seller_a = make_seller(self.user)
        user_b = make_user("09120000002")
        self.login(user_b)
        self.assertEqual(self.client.get(ME_URL).status_code, 404)
        self.login(self.user)
        r = self.client.get(ME_URL)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["id"], seller_a.id)

    def test_me_requires_login(self):
        self.assertEqual(self.client.get(ME_URL).status_code, 401)


class SellerStatusTransitionTests(TestCase):
    def setUp(self):
        self.user = make_user("09120000001")

    def seller_in(self, status):
        return make_seller(self.user, status=status)

    def test_incomplete_to_pending_review(self):
        s = self.seller_in(SellerStatus.INCOMPLETE)
        s = services.change_seller_status(seller=s, new_status=SellerStatus.PENDING_REVIEW)
        self.assertEqual(s.status, SellerStatus.PENDING_REVIEW)

    def test_pending_review_to_active_without_reason(self):
        s = self.seller_in(SellerStatus.PENDING_REVIEW)
        s = services.change_seller_status(seller=s, new_status=SellerStatus.ACTIVE)
        self.assertEqual(s.status, SellerStatus.ACTIVE)

    def test_reject_requires_reason(self):
        s = self.seller_in(SellerStatus.PENDING_REVIEW)
        with self.assertRaises(ReasonRequiredError):
            services.change_seller_status(seller=s, new_status=SellerStatus.REJECTED)
        s.refresh_from_db()
        self.assertEqual(s.status, SellerStatus.PENDING_REVIEW)

    def test_reject_with_reason_saves_reason(self):
        s = self.seller_in(SellerStatus.PENDING_REVIEW)
        s = services.change_seller_status(
            seller=s, new_status=SellerStatus.REJECTED, reason="مدارک ناخوانا"
        )
        self.assertEqual(s.status, SellerStatus.REJECTED)
        self.assertEqual(s.status_reason, "مدارک ناخوانا")

    def test_direct_activation_requires_reason(self):
        s = self.seller_in(SellerStatus.INCOMPLETE)
        with self.assertRaises(ReasonRequiredError):
            services.change_seller_status(seller=s, new_status=SellerStatus.ACTIVE)

    def test_direct_activation_with_reason(self):
        s = self.seller_in(SellerStatus.INCOMPLETE)
        s = services.change_seller_status(
            seller=s, new_status=SellerStatus.ACTIVE, reason="تایید تلفنی"
        )
        self.assertEqual(s.status, SellerStatus.ACTIVE)

    def test_invalid_transition_is_blocked(self):
        s = self.seller_in(SellerStatus.ACTIVE)
        with self.assertRaises(InvalidSellerTransitionError):
            services.change_seller_status(seller=s, new_status=SellerStatus.INCOMPLETE)

    def test_suspend_and_reactivate(self):
        s = self.seller_in(SellerStatus.ACTIVE)
        s = services.change_seller_status(
            seller=s, new_status=SellerStatus.SUSPENDED, reason="شکایت مشتری"
        )
        self.assertEqual(s.status, SellerStatus.SUSPENDED)
        s = services.change_seller_status(seller=s, new_status=SellerStatus.ACTIVE)
        self.assertEqual(s.status, SellerStatus.ACTIVE)

    def test_same_status_is_blocked(self):
        s = self.seller_in(SellerStatus.INCOMPLETE)
        with self.assertRaises(InvalidSellerTransitionError):
            services.change_seller_status(seller=s, new_status=SellerStatus.INCOMPLETE)

    def test_rejected_can_be_resubmitted(self):
        s = self.seller_in(SellerStatus.REJECTED)
        s = services.change_seller_status(seller=s, new_status=SellerStatus.PENDING_REVIEW)
        self.assertEqual(s.status, SellerStatus.PENDING_REVIEW)