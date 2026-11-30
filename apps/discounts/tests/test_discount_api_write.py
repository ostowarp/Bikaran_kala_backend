from datetime import timedelta

from django.utils import timezone

from apps.core.models import AuditLog
from apps.discounts.models import Discount

from .api_base import DiscountApiBase

MISSING_ID = 999999


class DiscountCreateApiTests(DiscountApiBase):
    def post(self, body, client=None):
        return (client or self.client).post(self.list_url(), body, format="json")

    def test_create_for_store_product(self):
        response = self.post({"store_product": self.offer.pk, "percent": 20})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["percent"], 20)
        self.assertEqual(response.data["target_type"], "product")
        self.assertEqual(response.data["channel"], "all")
        self.assertTrue(response.data["is_active"])
        self.assertTrue(response.data["is_current"])
        item = Discount.objects.get(pk=response.data["id"])
        self.assertEqual(item.store, self.store)
        self.assertEqual(item.created_by, self.owner)

    def test_create_for_store_category(self):
        response = self.post({"store_category": self.shelf.pk, "percent": 30})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["target_type"], "category")
        self.assertEqual(response.data["target_name"], "Drinks")
        self.assertEqual(response.data["store_category"], self.shelf.pk)

    def test_create_with_period_and_channel(self):
        now = timezone.now()
        response = self.post(
            {
                "store_product": self.offer.pk,
                "percent": 10,
                "starts_at": (now + timedelta(days=1)).isoformat(),
                "ends_at": (now + timedelta(days=2)).isoformat(),
                "channel": "marketplace",
            }
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["channel"], "marketplace")
        self.assertFalse(response.data["is_current"])
        item = Discount.objects.get(pk=response.data["id"])
        self.assertIsNotNone(item.starts_at)
        self.assertIsNotNone(item.ends_at)

    def test_create_writes_audit_log(self):
        self.post({"store_product": self.offer.pk, "percent": 20})
        logs = AuditLog.objects.filter(
            action="discounts.discount_created", actor=self.owner
        )
        self.assertEqual(logs.count(), 1)

    def test_target_errors_are_400(self):
        cases = {
            "none": {"percent": 10},
            "both": {
                "percent": 10,
                "store_product": self.offer.pk,
                "store_category": self.shelf.pk,
            },
            "foreign_product": {
                "percent": 10,
                "store_product": self.foreign_offer.pk,
            },
            "foreign_category": {
                "percent": 10,
                "store_category": self.foreign_shelf.pk,
            },
            "missing_product": {"percent": 10, "store_product": MISSING_ID},
            "missing_category": {"percent": 10, "store_category": MISSING_ID},
        }
        for label, body in cases.items():
            with self.subTest(case=label):
                self.assertEqual(self.post(body).status_code, 400)
        self.assertEqual(Discount.objects.count(), 0)

    def test_bad_values_are_400(self):
        now = timezone.now()
        past = (now - timedelta(hours=1)).isoformat()
        later = (now + timedelta(days=2)).isoformat()
        sooner = (now + timedelta(days=1)).isoformat()
        cases = [
            {"percent": 0},
            {"percent": 100},
            {"percent": "abc"},
            {"percent": True},
            {"percent": None},
            {"percent": 10, "channel": "pos"},
            {"percent": 10, "ends_at": past},
            {"percent": 10, "starts_at": later, "ends_at": sooner},
            {"percent": 10, "starts_at": "not-a-date"},
        ]
        for body in cases:
            with self.subTest(body=body):
                response = self.post({"store_product": self.offer.pk, **body})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(Discount.objects.count(), 0)

    def test_unknown_field_is_400(self):
        response = self.post(
            {"store_product": self.offer.pk, "percent": 10, "color": "red"}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Discount.objects.count(), 0)

    def test_missing_percent_is_400(self):
        response = self.post({"store_product": self.offer.pk})
        self.assertEqual(response.status_code, 400)

    def test_create_needs_price_permission(self):
        body = {"store_product": self.offer.pk, "percent": 10}
        refused = self.post(body, client=self.view_member())
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(Discount.objects.count(), 0)
        allowed = self.post(body, client=self.price_member())
        self.assertEqual(allowed.status_code, 201)


class DiscountUpdateApiTests(DiscountApiBase):
    def patch(self, item, body, client=None):
        return (client or self.client).patch(
            self.detail_url(item), body, format="json"
        )

    def test_patch_changes_percent_and_active(self):
        item = self.discount()
        response = self.patch(item, {"percent": 35, "is_active": False})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["percent"], 35)
        self.assertFalse(response.data["is_active"])
        self.assertFalse(response.data["is_current"])
        item.refresh_from_db()
        self.assertEqual(item.percent, 35)
        self.assertFalse(item.is_active)

    def test_patch_can_deactivate_expired_discount(self):
        now = timezone.now()
        item = self.discount(
            starts_at=now - timedelta(days=2), ends_at=now - timedelta(days=1)
        )
        response = self.patch(item, {"is_active": False})
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertFalse(item.is_active)

    def test_patch_clears_end_time(self):
        item = self.discount(ends_at=timezone.now() + timedelta(days=1))
        response = self.patch(item, {"ends_at": None})
        self.assertEqual(response.status_code, 200)
        item.refresh_from_db()
        self.assertIsNone(item.ends_at)

    def test_patch_cannot_change_target_or_store(self):
        item = self.discount()
        bodies = (
            {"store_product": self.offer.pk},
            {"store_category": self.shelf.pk},
            {"store": self.other_store.pk},
        )
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.patch(item, body).status_code, 400)

    def test_patch_bad_values_are_400(self):
        item = self.discount()
        past = (timezone.now() - timedelta(hours=1)).isoformat()
        bodies = (
            {"percent": 0},
            {"percent": 100},
            {"percent": True},
            {"channel": "pos"},
            {"is_active": "maybe"},
            {"ends_at": past},
        )
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.patch(item, body).status_code, 400)
        item.refresh_from_db()
        self.assertEqual(item.percent, 10)
        self.assertIsNone(item.ends_at)

    def test_patch_needs_price_permission(self):
        item = self.discount()
        refused = self.patch(item, {"percent": 50}, client=self.view_member())
        self.assertEqual(refused.status_code, 403)
        item.refresh_from_db()
        self.assertEqual(item.percent, 10)
        allowed = self.patch(item, {"percent": 50}, client=self.price_member())
        self.assertEqual(allowed.status_code, 200)
        item.refresh_from_db()
        self.assertEqual(item.percent, 50)

    def test_patch_other_store_discount_is_not_found(self):
        foreign = self.discount(
            store=self.other_store,
            created_by=self.other_owner,
            store_category=self.foreign_shelf,
        )
        response = self.patch(foreign, {"percent": 50})
        self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.percent, 10)

    def test_empty_patch_changes_nothing(self):
        item = self.discount()
        response = self.patch(item, {})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            AuditLog.objects.filter(action="discounts.discount_updated").count(), 0
        )

    def test_delete_is_not_allowed(self):
        item = self.discount()
        response = self.client.delete(self.detail_url(item))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(Discount.objects.filter(pk=item.pk).exists())