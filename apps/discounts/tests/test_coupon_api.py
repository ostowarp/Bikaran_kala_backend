"""Tests for store coupon API endpoints."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone

from apps.access.factories import make_store, make_user
from apps.catalog.factories import make_product, make_variant
from apps.discounts.models import Coupon
from apps.discounts.tests.api_base import CouponApiTestBase


class CouponListApiTests(CouponApiTestBase):
    def setUp(self):
        super().setUp()
        Coupon.objects.all().delete()

    def test_list_own_coupons(self):
        for i in range(3):
            self.coupon(code=f"LIST{i}")
        _, other_store = make_store()
        self.coupon(code="OTHER", store=other_store)
        response = self.get(self.list_url())
        if response.status_code != 200:
            print("ERROR:", response.status_code, response.json())
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data["count"], 3)

    def test_list_filter_by_target_type(self):
        self.coupon(code="ORD", target_type=Coupon.Target.ORDER)
        self.coupon(code="ST", target_type=Coupon.Target.STORE, target_store=self.store)
        response = self.get(self.list_url(), params={"target": "order"})
        if response.status_code != 200:
            print("ERROR:", response.status_code, response.json())
        data = response.json()
        print("Response:", data)
        self.assertEqual(data["count"], 1)

    def test_list_filter_by_active(self):
        now = timezone.now()
        day = timedelta(days=1)
        self.coupon(code="CURR")
        self.coupon(code="EXP", ends_at=now - day)
        self.coupon(code="INACT", is_active=False)
        self.coupon(code="SCHED", starts_at=now + day)

        response = self.get(self.list_url(), params={"active": "true"})
        self.assertEqual(response.json()["count"], 1)

        response = self.get(self.list_url(), params={"active": "false"})
        self.assertEqual(response.json()["count"], 3)

    def test_list_search_by_code(self):
        self.coupon(code="SAVE20")
        self.coupon(code="OFF10")
        response = self.get(self.list_url(), params={"search": "SAVE"})
        self.assertEqual(response.json()["count"], 1)
        self.assertEqual(response.json()["results"][0]["code"], "SAVE20")


class CouponCreateApiTests(CouponApiTestBase):
    def test_create_percent_coupon(self):
        data = {
            "code": "NEW20",
            "target_type": "order",
            "discount_type": "percent",
            "percent": 20,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        if response.status_code != 201:
            print("ERROR:", response.status_code, response.json())
        self.assertEqual(response.status_code, 201)
        coupon = Coupon.objects.get(code="NEW20")
        self.assertEqual(coupon.percent, 20)
        self.assertEqual(coupon.scope, Coupon.Scope.STORE)
        self.assertEqual(coupon.store, self.store)

    def test_create_fixed_coupon(self):
        data = {
            "code": "FIXED50",
            "target_type": "order",
            "discount_type": "fixed",
            "fixed_amount": 50000,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 201)
        coupon = Coupon.objects.get(code="FIXED50")
        self.assertEqual(coupon.fixed_amount, 50000)
        self.assertIsNone(coupon.percent)

    def test_create_store_target_coupon(self):
        data = {
            "code": "STORE10",
            "target_type": "store",
            "target_store": self.store.pk,
            "discount_type": "percent",
            "percent": 10,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 201)
        coupon = Coupon.objects.get(code="STORE10")
        self.assertEqual(coupon.target_type, Coupon.Target.STORE)
        self.assertEqual(coupon.target_store, self.store)

    def test_create_product_target_coupon(self):
        product = make_product(store=self.store, created_by=self.owner, name="P", status="approved")
        data = {
            "code": "PROD10",
            "target_type": "product",
            "target_product": product.pk,
            "discount_type": "percent",
            "percent": 10,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 201)
        coupon = Coupon.objects.get(code="PROD10")
        self.assertEqual(coupon.target_product, product)

    def test_create_category_target_coupon(self):
        from apps.catalog.factories import make_category
        category = make_category(name="Test Cat")
        data = {
            "code": "CAT10",
            "target_type": "category",
            "target_category": category.pk,
            "discount_type": "percent",
            "percent": 10,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 201)
        coupon = Coupon.objects.get(code="CAT10")
        self.assertEqual(coupon.target_category, category)

    def test_create_code_normalized_uppercase(self):
        data = {
            "code": "lowercase",
            "target_type": "order",
            "discount_type": "percent",
            "percent": 10,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 201)
        coupon = Coupon.objects.get(code="LOWERCASE")
        self.assertEqual(coupon.code, "LOWERCASE")

    def test_create_duplicate_code_fails(self):
        self.coupon(code="EXIST")
        data = {
            "code": "exist",
            "target_type": "order",
            "discount_type": "percent",
            "percent": 10,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 400)
        self.assertIn("code", response.json()["error"]["details"])

    def test_create_invalid_percent_fails(self):
        for bad in (0, 100):
            with self.subTest(percent=bad):
                data = {
                    "code": f"BAD{bad}",
                    "target_type": "order",
                    "discount_type": "percent",
                    "percent": bad,
                    "is_active": True,
                }
                response = self.post(self.list_url(), data)
                self.assertEqual(response.status_code, 400)

    def test_create_fixed_without_amount_fails(self):
        data = {
            "code": "NOAMT",
            "target_type": "order",
            "discount_type": "fixed",
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 400)

    def test_create_percent_with_fixed_amount_fails(self):
        data = {
            "code": "MIXED",
            "target_type": "order",
            "discount_type": "percent",
            "percent": 10,
            "fixed_amount": 5000,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 400)

    def test_create_product_target_other_store_fails(self):
        _, other_store = make_store()
        other_product = make_product(store=other_store, created_by=self.owner, name="OP", status="approved")
        data = {
            "code": "OTHERS",
            "target_type": "product",
            "target_product": other_product.pk,
            "discount_type": "percent",
            "percent": 10,
            "is_active": True,
        }
        response = self.post(self.list_url(), data)
        self.assertEqual(response.status_code, 400)


class CouponDetailApiTests(CouponApiTestBase):
    def test_retrieve_own_coupon(self):
        coupon = self.coupon(code="GET10")
        response = self.get(self.detail_url(coupon.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["code"], "GET10")

    def test_retrieve_other_store_coupon_404(self):
        _, other_store = make_store()
        coupon = self.coupon(code="OTHER", store=other_store)
        response = self.get(self.detail_url(coupon.pk))
        self.assertEqual(response.status_code, 404)

    def test_update_own_coupon(self):
        coupon = self.coupon(code="UPD10")
        response = self.patch(self.detail_url(coupon.pk), {"percent": 25})
        self.assertEqual(response.status_code, 200)
        coupon.refresh_from_db()
        self.assertEqual(coupon.percent, 25)

    def test_update_deactivate_coupon(self):
        coupon = self.coupon(code="ACTIVE", is_active=True)
        response = self.patch(self.detail_url(coupon.pk), {"is_active": False})
        self.assertEqual(response.status_code, 200)
        coupon.refresh_from_db()
        self.assertFalse(coupon.is_active)

    def test_update_other_store_coupon_404(self):
        _, other_store = make_store()
        coupon = self.coupon(code="OTHER", store=other_store)
        response = self.patch(self.detail_url(coupon.pk), {"percent": 50})
        self.assertEqual(response.status_code, 404)

    def test_update_code_not_allowed(self):
        coupon = self.coupon(code="NOCHANGE")
        response = self.patch(self.detail_url(coupon.pk), {"code": "HACKED"})
        self.assertEqual(response.status_code, 200)
        coupon.refresh_from_db()
        self.assertEqual(coupon.code, "NOCHANGE")

    def test_update_store_not_allowed(self):
        coupon = self.coupon()
        response = self.patch(self.detail_url(coupon.pk), {"store": None})
        self.assertEqual(response.status_code, 200)
        coupon.refresh_from_db()
        self.assertEqual(coupon.store, self.store)

    def test_delete_own_coupon(self):
        coupon = self.coupon(code="DEL10")
        response = self.delete(self.detail_url(coupon.pk))
        self.assertEqual(response.status_code, 204)
        self.assertFalse(Coupon.objects.filter(pk=coupon.pk).exists())

    def test_delete_other_store_coupon_404(self):
        _, other_store = make_store()
        coupon = self.coupon(code="OTHER", store=other_store)
        response = self.delete(self.detail_url(coupon.pk))
        self.assertEqual(response.status_code, 404)


class CouponPermissionTests(CouponApiTestBase):
    def test_anonymous_gets_401(self):
        from rest_framework.test import APIClient
        client = APIClient()
        response = client.get(self.list_url())
        self.assertEqual(response.status_code, 401)

    def test_user_without_store_gets_404(self):
        user = make_user()
        response = self.get(self.list_url(), user=user)
        self.assertEqual(response.status_code, 404)

    def test_member_without_permission_gets_403(self):
        from apps.access.factories import add_member
        user, _ = add_member(self.store, [])
        response = self.get(self.list_url(), user=user)
        self.assertEqual(response.status_code, 403)