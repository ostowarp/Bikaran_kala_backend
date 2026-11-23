from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.catalog.factories import client_for, items
from apps.pricing.factories import make_tax_class, make_tax_rate
from apps.pricing.models import StorePricingSettings, TaxClass, TaxRate

CLASS_VIEW = "pricing.tax_class.view"
CLASS_MANAGE = "pricing.tax_class.manage"
RATE_VIEW = "pricing.tax_rate.view"
RATE_MANAGE = "pricing.tax_rate.manage"
NO_ACCESS = "customers.customer.view"


def error_code(response):
    return response.data["error"]["code"]


class TaxClassApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.viewer, _ = add_member(self.store, {CLASS_VIEW})
        self.manager, _ = add_member(self.store, {CLASS_VIEW, CLASS_MANAGE})
        self.list_url = reverse("pricing-tax-class-list", args=[self.store.pk])

    def _detail_url(self, tax_class):
        return reverse(
            "pricing-tax-class-detail", args=[self.store.pk, tax_class.pk]
        )

    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.list_url)
        self.assertIn(response.status_code, (401, 403))

    def test_stranger_gets_404_on_list(self):
        response = client_for(make_user()).get(self.list_url)
        self.assertEqual(response.status_code, 404)

    def test_stranger_gets_404_on_create_and_nothing_is_saved(self):
        response = client_for(make_user()).post(
            self.list_url, {"name": "عمومی"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(TaxClass.objects.count(), 0)

    def test_unknown_store_returns_404(self):
        url = reverse("pricing-tax-class-list", args=[999999])
        self.assertEqual(client_for(self.owner).get(url).status_code, 404)

    def test_member_without_permission_gets_403_on_list(self):
        member, _ = add_member(self.store, {NO_ACCESS})
        self.assertEqual(client_for(member).get(self.list_url).status_code, 403)

    def test_viewer_can_list_but_cannot_create(self):
        api = client_for(self.viewer)
        self.assertEqual(api.get(self.list_url).status_code, 200)
        response = api.post(self.list_url, {"name": "عمومی"}, format="json")
        self.assertEqual(response.status_code, 403)
        self.assertEqual(TaxClass.objects.count(), 0)

    def test_manager_creates_tax_class(self):
        response = client_for(self.manager).post(
            self.list_url,
            {"name": "عمومی", "description": "کالاهای معمولی"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["name"], "عمومی")
        self.assertIs(response.data["is_active"], True)
        self.assertIsNone(response.data["current_rate_in_store"])
        saved = TaxClass.objects.get(pk=response.data["id"])
        self.assertEqual(saved.store_id, self.store.pk)

    def test_list_shows_only_this_store_classes(self):
        mine = make_tax_class(store=self.store, name="الف")
        _owner, other_store = make_store()
        make_tax_class(store=other_store, name="ب")
        response = client_for(self.viewer).get(self.list_url)
        self.assertEqual([row["id"] for row in items(response)], [mine.pk])

    def test_list_filters_inactive(self):
        active = make_tax_class(store=self.store, name="فعال")
        inactive = make_tax_class(store=self.store, name="غیرفعال", is_active=False)
        api = client_for(self.viewer)
        everything = {row["id"] for row in items(api.get(self.list_url))}
        only_active = {
            row["id"]
            for row in items(api.get(self.list_url + "?include_inactive=false"))
        }
        self.assertEqual(everything, {active.pk, inactive.pk})
        self.assertEqual(only_active, {active.pk})

    def test_list_invalid_include_inactive_returns_400(self):
        response = client_for(self.viewer).get(self.list_url + "?include_inactive=x")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")

    def test_create_duplicate_name_returns_400(self):
        make_tax_class(store=self.store, name="عمومی")
        response = client_for(self.manager).post(
            self.list_url, {"name": "عمومی"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "tax_class_name_exists")

    def test_create_without_name_returns_validation_error(self):
        response = client_for(self.manager).post(self.list_url, {}, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "validation_error")
        self.assertIn("name", response.data["error"]["details"])

    def test_detail_returns_class_with_current_rates(self):
        tax_class = make_tax_class(store=self.store)
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("9"),
            rate_percent_online=Decimal("10"),
            effective_from=timezone.now() - timedelta(days=1),
        )
        response = client_for(self.viewer).get(self._detail_url(tax_class))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["current_rate_in_store"], "9.00")
        self.assertEqual(response.data["current_rate_online"], "10.00")

    def test_detail_of_other_store_class_returns_404(self):
        _owner, other_store = make_store()
        foreign = make_tax_class(store=other_store)
        url = reverse(
            "pricing-tax-class-detail", args=[self.store.pk, foreign.pk]
        )
        response = client_for(self.owner).get(url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "tax_class_not_found")

    def test_detail_missing_returns_404(self):
        url = reverse("pricing-tax-class-detail", args=[self.store.pk, 999999])
        response = client_for(self.owner).get(url)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "tax_class_not_found")

    def test_patch_updates_class(self):
        tax_class = make_tax_class(store=self.store, name="قدیمی")
        response = client_for(self.manager).patch(
            self._detail_url(tax_class),
            {"name": "جدید", "is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "جدید")
        tax_class.refresh_from_db()
        self.assertEqual(tax_class.name, "جدید")
        self.assertFalse(tax_class.is_active)

    def test_patch_requires_manage_permission(self):
        tax_class = make_tax_class(store=self.store, name="قدیمی")
        response = client_for(self.viewer).patch(
            self._detail_url(tax_class), {"name": "جدید"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        tax_class.refresh_from_db()
        self.assertEqual(tax_class.name, "قدیمی")

    def test_patch_rejects_store_field(self):
        tax_class = make_tax_class(store=self.store)
        response = client_for(self.manager).patch(
            self._detail_url(tax_class), {"store": 999}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")
        tax_class.refresh_from_db()
        self.assertEqual(tax_class.store_id, self.store.pk)

    def test_patch_cannot_deactivate_default_class(self):
        tax_class = make_tax_class(store=self.store)
        StorePricingSettings.objects.create(
            store=self.store, default_tax_class=tax_class
        )
        response = client_for(self.manager).patch(
            self._detail_url(tax_class), {"is_active": False}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")
        tax_class.refresh_from_db()
        self.assertTrue(tax_class.is_active)

    def test_patch_on_other_store_class_returns_404_and_changes_nothing(self):
        _owner, other_store = make_store()
        foreign = make_tax_class(store=other_store, name="دیگری")
        url = reverse(
            "pricing-tax-class-detail", args=[self.store.pk, foreign.pk]
        )
        response = client_for(self.owner).patch(
            url, {"name": "هک"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        foreign.refresh_from_db()
        self.assertEqual(foreign.name, "دیگری")

    def test_delete_is_not_allowed(self):
        tax_class = make_tax_class(store=self.store)
        response = client_for(self.owner).delete(self._detail_url(tax_class))
        self.assertEqual(response.status_code, 405)
        self.assertTrue(TaxClass.objects.filter(pk=tax_class.pk).exists())


class TaxRateApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.tax_class = make_tax_class(store=self.store)
        self.viewer, _ = add_member(self.store, {RATE_VIEW})
        self.manager, _ = add_member(self.store, {RATE_VIEW, RATE_MANAGE})
        self.url = self._url(self.tax_class)

    def _url(self, tax_class, store=None):
        store = store or self.store
        return reverse("pricing-tax-rate-list", args=[store.pk, tax_class.pk])

    def test_stranger_gets_404_on_list(self):
        self.assertEqual(client_for(make_user()).get(self.url).status_code, 404)

    def test_list_requires_rate_view_permission(self):
        member, _ = add_member(self.store, {CLASS_VIEW})
        self.assertEqual(client_for(member).get(self.url).status_code, 403)

    def test_list_is_newest_first(self):
        now = timezone.now()
        old = make_tax_rate(
            tax_class=self.tax_class,
            rate_percent_in_store=Decimal("9"),
            effective_from=now - timedelta(days=3),
        )
        new = make_tax_rate(
            tax_class=self.tax_class,
            rate_percent_in_store=Decimal("10"),
            effective_from=now - timedelta(days=1),
        )
        response = client_for(self.viewer).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in items(response)], [new.pk, old.pk])

    def test_list_for_other_store_class_returns_404(self):
        _owner, other_store = make_store()
        foreign = make_tax_class(store=other_store)
        response = client_for(self.owner).get(self._url(foreign))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "tax_class_not_found")

    def test_viewer_cannot_create(self):
        response = client_for(self.viewer).post(
            self.url, {"rate_percent_in_store": "9"}, format="json"
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(TaxRate.objects.count(), 0)

    def test_create_returns_201(self):
        response = client_for(self.manager).post(
            self.url,
            {"rate_percent_in_store": "9", "rate_percent_online": "10"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["rate_percent_in_store"], "9.00")
        self.assertEqual(response.data["rate_percent_online"], "10.00")
        self.assertEqual(response.data["tax_class"], self.tax_class.pk)
        self.assertEqual(response.data["created_by"], self.manager.pk)
        self.assertEqual(TaxRate.objects.filter(tax_class=self.tax_class).count(), 1)

    def test_online_defaults_to_in_store_when_missing(self):
        response = client_for(self.manager).post(
            self.url, {"rate_percent_in_store": "9"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["rate_percent_online"], "9.00")

    def test_online_null_defaults_to_in_store(self):
        response = client_for(self.manager).post(
            self.url,
            {"rate_percent_in_store": "9", "rate_percent_online": None},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["rate_percent_online"], "9.00")

    def test_zero_percent_is_allowed(self):
        response = client_for(self.manager).post(
            self.url, {"rate_percent_in_store": "0"}, format="json"
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["rate_percent_in_store"], "0.00")
        self.assertEqual(response.data["rate_percent_online"], "0.00")

    def test_create_with_invalid_percent_returns_validation_error(self):
        for value in ("abc", "101", "-1", "9.999", ""):
            with self.subTest(value=value):
                response = client_for(self.manager).post(
                    self.url, {"rate_percent_in_store": value}, format="json"
                )
                self.assertEqual(response.status_code, 400)
                self.assertEqual(error_code(response), "validation_error")
        self.assertEqual(TaxRate.objects.count(), 0)

    def test_create_for_inactive_class_returns_400(self):
        inactive = make_tax_class(store=self.store, name="غیرفعال", is_active=False)
        response = client_for(self.manager).post(
            self._url(inactive), {"rate_percent_in_store": "9"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")
        self.assertEqual(TaxRate.objects.count(), 0)

    def test_create_same_time_twice_returns_conflict(self):
        payload = {
            "rate_percent_in_store": "9",
            "effective_from": "2026-01-01T10:00:00Z",
        }
        api = client_for(self.manager)
        self.assertEqual(api.post(self.url, payload, format="json").status_code, 201)
        response = api.post(self.url, payload, format="json")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "tax_rate_time_conflict")
        self.assertEqual(TaxRate.objects.count(), 1)

    def test_create_for_other_store_class_returns_404_and_saves_nothing(self):
        _owner, other_store = make_store()
        foreign = make_tax_class(store=other_store)
        response = client_for(self.owner).post(
            self._url(foreign), {"rate_percent_in_store": "9"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(TaxRate.objects.count(), 0)

    def test_rates_cannot_be_modified(self):
        api = client_for(self.owner)
        for method in (api.put, api.patch, api.delete):
            with self.subTest(method=method.__name__):
                self.assertEqual(method(self.url).status_code, 405)