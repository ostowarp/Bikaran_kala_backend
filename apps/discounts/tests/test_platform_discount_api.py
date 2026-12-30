"""API tests of the platform discount (admin)."""
from datetime import timedelta

from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access.factories import add_platform_member
from apps.catalog.factories import client_for, items
from apps.catalog.models import Category
from apps.core.models import AuditLog
from apps.discounts.models import PlatformDiscount
from apps.discounts.tests.base import DiscountTestBase

VIEW = "platform.marketing.discount.view"
MANAGE = "platform.marketing.discount.manage"
MISSING_ID = 99999999
CREATED = "discounts.platform_discount_created"
UPDATED = "discounts.platform_discount_updated"


class PlatformApiBase(DiscountTestBase):
    def setUp(self):
        super().setUp()
        self.writer_user, _ = add_platform_member([MANAGE])
        self.writer = client_for(self.writer_user)
        self.reader = client_for(add_platform_member([VIEW])[0])
        self.nobody = client_for(add_platform_member([])[0])
        self.seller = client_for(self.owner)
        self.list_url = reverse("platform-discount-list")
        self.root = Category.objects.create(name="Root", slug="root")

    def detail_url(self, discount_id):
        return reverse("platform-discount-detail", args=[discount_id])

    def make(self, percent=10, **values):
        values.setdefault("target_type", "all")
        values.setdefault("created_by", self.owner)
        return PlatformDiscount.objects.create(percent=percent, **values)

    def post(self, body, client=None):
        client = client or self.writer
        return client.post(self.list_url, body, format="json")

    def patch(self, discount, body, client=None):
        client = client or self.writer
        url = self.detail_url(discount.pk)
        return client.patch(url, body, format="json")

    def log_count(self, action):
        return AuditLog.objects.filter(action=action).count()


class AccessTests(PlatformApiBase):
    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.list_url)
        self.assertIn(response.status_code, (401, 403))

    def test_list_needs_view_permission(self):
        self.assertEqual(self.nobody.get(self.list_url).status_code, 403)
        self.assertEqual(self.seller.get(self.list_url).status_code, 403)

    def test_manage_includes_view(self):
        self.assertEqual(self.writer.get(self.list_url).status_code, 200)
        self.assertEqual(self.reader.get(self.list_url).status_code, 200)

    def test_detail_needs_view_permission(self):
        url = self.detail_url(self.make().pk)
        self.assertEqual(self.nobody.get(url).status_code, 403)
        self.assertEqual(self.reader.get(url).status_code, 200)

    def test_create_needs_manage_permission(self):
        body = {"target_type": "all", "percent": 10}
        for client in (self.reader, self.nobody, self.seller):
            self.assertEqual(self.post(body, client).status_code, 403)
        self.assertEqual(PlatformDiscount.objects.count(), 0)

    def test_patch_needs_manage_permission(self):
        discount = self.make(10)
        for client in (self.reader, self.nobody, self.seller):
            response = self.patch(discount, {"percent": 20}, client)
            self.assertEqual(response.status_code, 403)
        discount.refresh_from_db()
        self.assertEqual(discount.percent, 10)


class CreateTests(PlatformApiBase):
    def test_create_for_all(self):
        response = self.post({"target_type": "all", "percent": 15})
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["target_type"], "all")
        self.assertEqual(body["percent"], 15)
        self.assertTrue(body["is_current"])
        discount = PlatformDiscount.objects.get()
        self.assertEqual(discount.created_by_id, self.writer_user.pk)

    def test_create_for_catalog_product(self):
        response = self.post(
            {
                "target_type": "product",
                "catalog_product": self.product.pk,
                "percent": 10,
            }
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["catalog_product"], self.product.pk)

    def test_create_for_category(self):
        response = self.post(
            {"target_type": "category", "category": self.root.pk, "percent": 5}
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["category"], self.root.pk)

    def test_create_with_period(self):
        now = timezone.now()
        response = self.post(
            {
                "target_type": "all",
                "percent": 10,
                "starts_at": (now + timedelta(days=1)).isoformat(),
                "ends_at": (now + timedelta(days=2)).isoformat(),
            }
        )
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.json()["is_current"])

    def test_create_writes_audit_log(self):
        self.post({"target_type": "all", "percent": 15})
        self.assertEqual(self.log_count(CREATED), 1)
        log = AuditLog.objects.get(action=CREATED)
        self.assertEqual(log.actor_id, self.writer_user.pk)

    def test_target_errors_are_400(self):
        product = self.product.pk
        root = self.root.pk
        cases = {
            "all_with_product": {
                "target_type": "all",
                "catalog_product": product,
            },
            "all_with_category": {"target_type": "all", "category": root},
            "product_without_id": {"target_type": "product"},
            "category_without_id": {"target_type": "category"},
            "product_with_category": {
                "target_type": "product",
                "catalog_product": product,
                "category": root,
            },
            "category_with_product": {
                "target_type": "category",
                "catalog_product": product,
                "category": root,
            },
            "missing_product": {
                "target_type": "product",
                "catalog_product": MISSING_ID,
            },
            "missing_category": {
                "target_type": "category",
                "category": MISSING_ID,
            },
            "bad_type": {"target_type": "everything"},
            "no_type": {},
        }
        for name, body in cases.items():
            with self.subTest(name):
                response = self.post({"percent": 10, **body})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(PlatformDiscount.objects.count(), 0)

    def test_bad_values_are_400(self):
        now = timezone.now()
        cases = {
            "zero": {"percent": 0},
            "hundred": {"percent": 100},
            "text": {"percent": "abc"},
            "fraction": {"percent": 10.5},
            "null": {"percent": None},
            "ended_in_the_past": {
                "percent": 10,
                "ends_at": (now - timedelta(days=1)).isoformat(),
            },
            "ends_before_start": {
                "percent": 10,
                "starts_at": (now + timedelta(days=2)).isoformat(),
                "ends_at": (now + timedelta(days=1)).isoformat(),
            },
            "bad_date": {"percent": 10, "starts_at": "not a date"},
        }
        for name, body in cases.items():
            with self.subTest(name):
                response = self.post({"target_type": "all", **body})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(PlatformDiscount.objects.count(), 0)

    def test_missing_percent_is_400(self):
        self.assertEqual(self.post({"target_type": "all"}).status_code, 400)

    def test_unknown_field_is_400(self):
        response = self.post(
            {"target_type": "all", "percent": 10, "color": "red"}
        )
        self.assertEqual(response.status_code, 400)

    def test_channel_is_not_accepted(self):
        response = self.post(
            {"target_type": "all", "percent": 10, "channel": "all"}
        )
        self.assertEqual(response.status_code, 400)

    def test_multipart_is_415(self):
        response = self.writer.post(
            self.list_url,
            {"target_type": "all", "percent": 10},
            format="multipart",
        )
        self.assertEqual(response.status_code, 415)


class ListTests(PlatformApiBase):
    def test_list_is_newest_first(self):
        first = self.make(10)
        second = self.make(20)
        ids = [row["id"] for row in items(self.reader.get(self.list_url))]
        self.assertEqual(ids, [second.pk, first.pk])

    def test_list_filters_by_target(self):
        self.make(10)
        shelf = self.make(
            10, target_type="category", category=self.root
        )
        response = self.reader.get(self.list_url + "?target=category")
        ids = [row["id"] for row in items(response)]
        self.assertEqual(ids, [shelf.pk])

    def test_list_filters_by_active(self):
        current = self.make(10)
        old = self.make(10, ends_at=timezone.now() - timedelta(days=1))
        response = self.reader.get(self.list_url + "?active=false")
        ids = [row["id"] for row in items(response)]
        self.assertEqual(ids, [old.pk])
        response = self.reader.get(self.list_url + "?active=true")
        ids = [row["id"] for row in items(response)]
        self.assertEqual(ids, [current.pk])

    def test_bad_filters_are_400(self):
        for query in ("?target=everything", "?active=maybe"):
            with self.subTest(query):
                response = self.reader.get(self.list_url + query)
                self.assertEqual(response.status_code, 400)

    def test_row_has_the_expected_fields(self):
        self.make(10)
        row = items(self.reader.get(self.list_url))[0]
        self.assertEqual(
            set(row),
            {
                "id",
                "target_type",
                "catalog_product",
                "category",
                "target_name",
                "percent",
                "starts_at",
                "ends_at",
                "is_active",
                "is_current",
                "created_at",
                "updated_at",
            },
        )

    def test_target_name_of_a_product(self):
        self.make(
            10, target_type="product", catalog_product=self.product
        )
        row = items(self.reader.get(self.list_url))[0]
        self.assertEqual(row["target_name"], self.product.name)


class DetailTests(PlatformApiBase):
    def test_get_one(self):
        discount = self.make(25)
        response = self.reader.get(self.detail_url(discount.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["percent"], 25)

    def test_missing_is_404(self):
        url = self.detail_url(MISSING_ID)
        self.assertEqual(self.reader.get(url).status_code, 404)
        response = self.writer.patch(url, {"percent": 10}, format="json")
        self.assertEqual(response.status_code, 404)

    def test_patch_changes_percent_and_active(self):
        discount = self.make(10)
        response = self.patch(discount, {"percent": 30, "is_active": False})
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["percent"], 30)
        self.assertFalse(body["is_active"])
        self.assertFalse(body["is_current"])
        self.assertEqual(self.log_count(UPDATED), 1)

    def test_patch_cannot_change_the_target(self):
        discount = self.make(10)
        for body in (
            {"target_type": "product"},
            {"catalog_product": self.product.pk},
            {"category": self.root.pk},
        ):
            with self.subTest(body):
                self.assertEqual(self.patch(discount, body).status_code, 400)

    def test_patch_bad_values_are_400(self):
        now = timezone.now()
        discount = self.make(10, starts_at=now + timedelta(days=1))
        cases = {
            "zero": {"percent": 0},
            "hundred": {"percent": 100},
            "past_end": {"ends_at": (now - timedelta(days=1)).isoformat()},
            "end_before_start": {
                "ends_at": (now + timedelta(hours=12)).isoformat()
            },
            "bad_flag": {"is_active": "maybe"},
        }
        for name, body in cases.items():
            with self.subTest(name):
                self.assertEqual(self.patch(discount, body).status_code, 400)
        discount.refresh_from_db()
        self.assertEqual(discount.percent, 10)

    def test_patch_can_deactivate_an_expired_discount(self):
        past = timezone.now() - timedelta(days=1)
        discount = self.make(10, ends_at=past)
        response = self.patch(discount, {"is_active": False})
        self.assertEqual(response.status_code, 200)

    def test_patch_clears_the_end_time(self):
        later = timezone.now() + timedelta(days=1)
        discount = self.make(10, ends_at=later)
        response = self.patch(discount, {"ends_at": None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["ends_at"])

    def test_empty_patch_changes_nothing(self):
        discount = self.make(10)
        response = self.patch(discount, {})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.log_count(UPDATED), 0)

    def test_delete_and_put_are_not_allowed(self):
        url = self.detail_url(self.make(10).pk)
        self.assertEqual(self.writer.delete(url).status_code, 405)
        response = self.writer.put(url, {"percent": 10}, format="json")
        self.assertEqual(response.status_code, 405)
        self.assertEqual(PlatformDiscount.objects.count(), 1)