"""Tests for platform coupon API endpoints."""
from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access.factories import add_platform_member, make_user
from apps.catalog.factories import client_for, make_category, make_product
from apps.discounts.models import Coupon

VIEW = "platform.marketing.coupon.view"
MANAGE = "platform.marketing.coupon.manage"


class PlatformCouponApiBase(TestCase):
    def setUp(self):
        self.writer_user, _ = add_platform_member([MANAGE])
        self.writer = client_for(self.writer_user)
        self.reader = client_for(add_platform_member([VIEW])[0])
        self.nobody = client_for(add_platform_member([])[0])
        self.seller = client_for(make_user())
        self.list_url = reverse("platform-coupon-list")
        self.root = make_category(name="Root", slug="root")

    def detail_url(self, coupon_id):
        return reverse("platform-coupon-detail", args=[coupon_id])

    def post(self, body, client=None):
        client = client or self.writer
        return client.post(self.list_url, body, format="json")

    def patch(self, coupon, body, client=None):
        client = client or self.writer
        return client.patch(self.detail_url(coupon.pk), body, format="json")

    def make_coupon(self, **values):
        values.setdefault("scope", Coupon.Scope.PLATFORM)
        values.setdefault("store", None)
        values.setdefault("created_by", self.writer_user)
        values.setdefault("code", "PC10")
        values.setdefault("target_type", Coupon.Target.ORDER)
        values.setdefault("discount_type", Coupon.DiscountType.PERCENT)
        values.setdefault("percent", 10)
        values.setdefault("is_active", True)
        return Coupon.objects.create(**values)


class AccessTests(PlatformCouponApiBase):
    def setUp(self):
        super().setUp()

    def test_anonymous_rejected(self):
        self.assertIn(APIClient().get(self.list_url).status_code, (401, 403))

    def test_list_needs_view(self):
        self.assertEqual(self.nobody.get(self.list_url).status_code, 403)
        self.assertEqual(self.seller.get(self.list_url).status_code, 403)
        self.assertEqual(self.reader.get(self.list_url).status_code, 200)

    def test_create_needs_manage(self):
        body = {"code": "X", "target_type": "order", "discount_type": "percent", "percent": 10}
        for c in (self.reader, self.nobody, self.seller):
            self.assertEqual(self.post(body, c).status_code, 403)

    def test_detail_needs_view(self):
        coupon = self.make_coupon()
        url = self.detail_url(coupon.pk)
        self.assertEqual(self.nobody.get(url).status_code, 403)
        self.assertEqual(self.reader.get(url).status_code, 200)

    def test_patch_needs_manage(self):
        coupon = self.make_coupon()
        for c in (self.reader, self.nobody, self.seller):
            self.assertEqual(self.patch(coupon, {"percent": 20}, c).status_code, 403)


class CrudTests(PlatformCouponApiBase):
    def setUp(self):
        super().setUp()

    def test_create_percent(self):
        body = {"code": "NEW20", "target_type": "order", "discount_type": "percent", "percent": 20, "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 201)
        c = Coupon.objects.get(code="NEW20")
        self.assertEqual(c.scope, Coupon.Scope.PLATFORM)
        self.assertIsNone(c.store)

    def test_create_fixed(self):
        body = {"code": "FIXED50", "target_type": "order", "discount_type": "fixed", "fixed_amount": 50000, "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 201)

    def test_create_store_target(self):
        from apps.access.factories import make_store
        _, store = make_store()
        body = {"code": "ST", "target_type": "store", "target_store": store.pk, "discount_type": "percent", "percent": 10, "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 201)

    def test_create_product_target(self):
        product = make_product(store=None, created_by=self.writer_user, name="P", status="approved")
        body = {"code": "PR", "target_type": "product", "target_product": product.pk, "discount_type": "percent", "percent": 10, "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 201)

    def test_create_category_target(self):
        body = {"code": "CAT", "target_type": "category", "target_category": self.root.pk, "discount_type": "percent", "percent": 10, "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 201)

    def test_create_duplicate_fails(self):
        self.make_coupon(code="EXIST")
        body = {"code": "exist", "target_type": "order", "discount_type": "percent", "percent": 10, "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 400)

    def test_create_invalid_percent_fails(self):
        for bad in (0, 100):
            body = {"code": f"BAD{bad}", "target_type": "order", "discount_type": "percent", "percent": bad, "is_active": True}
            r = self.post(body)
            self.assertEqual(r.status_code, 400)

    def test_create_fixed_without_amount_fails(self):
        body = {"code": "NOAMT", "target_type": "order", "discount_type": "fixed", "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 400)

    def test_create_percent_with_fixed_amount_fails(self):
        body = {"code": "MIXED", "target_type": "order", "discount_type": "percent", "percent": 10, "fixed_amount": 5000, "is_active": True}
        r = self.post(body)
        self.assertEqual(r.status_code, 400)

    def test_list(self):
        for i in range(3):
            self.make_coupon(code=f"LIST{i}")
        r = self.writer.get(self.list_url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["count"], 3)

    def test_list_filter_target(self):
        self.make_coupon(code="ORD", target_type=Coupon.Target.ORDER)
        from apps.access.factories import make_store
        _, store = make_store()
        self.make_coupon(code="ST", target_type=Coupon.Target.STORE, target_store=store)
        r = self.writer.get(self.list_url, {"target": "order"})
        self.assertEqual(r.json()["count"], 1)

    def test_list_filter_active(self):
        now = timezone.now()
        day = timedelta(days=1)
        self.make_coupon(code="CURR")
        self.make_coupon(code="EXP", ends_at=now - day)
        self.make_coupon(code="INACT", is_active=False)
        self.make_coupon(code="SCHED", starts_at=now + day)
        r = self.writer.get(self.list_url, {"active": "true"})
        self.assertEqual(r.json()["count"], 1)
        r = self.writer.get(self.list_url, {"active": "false"})
        self.assertEqual(r.json()["count"], 3)

    def test_list_search(self):
        Coupon.objects.all().delete()
        self.make_coupon(code="SAVE20")
        self.make_coupon(code="OFF10")
        r = self.writer.get(self.list_url, {"search": "SAVE"})
        self.assertEqual(r.json()["count"], 1)
        self.assertEqual(r.json()["results"][0]["code"], "SAVE20")

    def test_retrieve(self):
        coupon = self.make_coupon(code="GET10")
        r = self.writer.get(self.detail_url(coupon.pk))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["code"], "GET10")

    def test_retrieve_missing_404(self):
        r = self.writer.get(self.detail_url(99999999))
        self.assertEqual(r.status_code, 404)

    def test_update_own(self):
        coupon = self.make_coupon(code="UPD10")
        r = self.patch(coupon, {"percent": 25})
        self.assertEqual(r.status_code, 200)
        coupon.refresh_from_db()
        self.assertEqual(coupon.percent, 25)

    def test_update_deactivate(self):
        coupon = self.make_coupon(code="ACTIVE", is_active=True)
        r = self.patch(coupon, {"is_active": False})
        self.assertEqual(r.status_code, 200)
        coupon.refresh_from_db()
        self.assertFalse(coupon.is_active)

    def test_update_missing_404(self):
        r = self.writer.patch(self.detail_url(99999999), {"percent": 50}, format="json")
        self.assertEqual(r.status_code, 404)

    def test_update_code_ignored(self):
        coupon = self.make_coupon(code="NOCHANGE")
        r = self.patch(coupon, {"code": "HACKED"})
        self.assertEqual(r.status_code, 200)
        coupon.refresh_from_db()
        self.assertEqual(coupon.code, "NOCHANGE")

    def test_delete_own(self):
        coupon = self.make_coupon(code="DEL10")
        r = self.writer.delete(self.detail_url(coupon.pk))
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Coupon.objects.filter(pk=coupon.pk).exists())

    def test_delete_missing_404(self):
        r = self.writer.delete(self.detail_url(99999999))
        self.assertEqual(r.status_code, 404)
