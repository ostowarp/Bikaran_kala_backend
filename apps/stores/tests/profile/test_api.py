from django.test import TestCase
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.sellers.models import Seller, SellerType
from apps.stores.models import Store, StoreStatus

PASSWORD = "Str0ng-pass-123"


def create_user_and_seller(phone, seller_name):
    user = User.objects.create_user(phone_number=phone, password=PASSWORD)
    seller = Seller.objects.create(
        owner=user,
        seller_type=SellerType.PERSONAL,
        name=seller_name,
        phone_number=phone,
    )
    return user, seller


class StoreAPITests(TestCase):

    def test_create_store_with_invalid_slug_is_rejected(self):
        self.client.force_authenticate(user=self.user1)
        r = self.client.post("/api/v1/stores/", {
            "name": "فروشگاه",
            "slug": "!!!",
            "phone_number": "09121111111",
        }, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertEqual(r.json()["error"]["code"], "validation_error")
        self.assertEqual(Store.objects.filter(seller=self.seller1).count(), 1)

        
    def setUp(self):
        self.user1, self.seller1 = create_user_and_seller("09121111111", "فروشنده اول")
        self.user2, self.seller2 = create_user_and_seller("09122222222", "فروشنده دوم")

        self.store1 = Store.objects.create(
            seller=self.seller1,
            name="فروشگاه اول من",
            slug="store-one",
            phone_number="09121111111",
        )

        self.client = APIClient()

    def test_user_without_seller_cannot_create_store(self):
        regular_user = User.objects.create_user(phone_number="09123333333", password=PASSWORD)
        self.client.force_authenticate(user=regular_user)

        r = self.client.post("/api/v1/stores/", {
            "name": "فروشگاه غیرمجاز",
            "phone_number": "09123333333"
        }, format="json")

        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["error"]["code"], "permission_denied")

    def test_seller_can_create_first_and_second_store(self):
        self.client.force_authenticate(user=self.user1)

        # ساخت شعبه دوم برای همین فروشنده
        r = self.client.post("/api/v1/stores/", {
            "name": "فروشگاه دوم من",
            "phone_number": "09121111111"
        }, format="json")

        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["status"], "pending")
        self.assertEqual(Store.objects.filter(seller=self.seller1).count(), 2)

    def test_list_stores_only_returns_own_stores(self):
        # فروشنده دوم هم یک فروشگاه می‌سازد
        Store.objects.create(
            seller=self.seller2,
            name="فروشگاه فروشنده دوم",
            slug="store-two",
            phone_number="09122222222",
        )

        # ورود با کاربر ۱
        self.client.force_authenticate(user=self.user1)
        r = self.client.get("/api/v1/stores/")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["id"], self.store1.id)

    def test_anti_idor_user_cannot_view_another_seller_store(self):
        """تست امنیت: فروشنده ۲ نباید بتواند فروشگاه فروشنده ۱ را ببیند!"""
        self.client.force_authenticate(user=self.user2)
        r = self.client.get(f"/api/v1/stores/{self.store1.id}/")

        # باید خطای 404 بدهد (انگار وجود ندارد)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(r.json()["error"]["code"], "not_found")

    def test_anti_idor_user_cannot_update_another_seller_store(self):
        """تست امنیت: فروشنده ۲ نباید بتواند اطلاعات فروشگاه فروشنده ۱ را ویرایش کند!"""
        self.client.force_authenticate(user=self.user2)
        r = self.client.patch(f"/api/v1/stores/{self.store1.id}/", {
            "name": "تلاش برای هک نام فروشگاه"
        }, format="json")

        self.assertEqual(r.status_code, 404)
        self.store1.refresh_from_db()
        self.assertEqual(self.store1.name, "فروشگاه اول من")

    def test_owner_can_update_own_store(self):
        self.client.force_authenticate(user=self.user1)
        r = self.client.patch(f"/api/v1/stores/{self.store1.id}/", {
            "name": "نام ویرایش شده"
        }, format="json")

        self.assertEqual(r.status_code, 200)
        self.store1.refresh_from_db()
        self.assertEqual(self.store1.name, "نام ویرایش شده")