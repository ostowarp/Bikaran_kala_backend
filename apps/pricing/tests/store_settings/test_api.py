from django.test import TestCase
from django.urls import reverse

from apps.access.factories import add_member, make_store, make_user
from apps.pricing.factories import make_tax_class
from apps.pricing.models import StorePricingSettings
from apps.catalog.factories import client_for

class StorePricingSettingsApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse(
            "pricing-settings-detail",
            kwargs={"store_id": self.store.pk},
        )

    def _client_for(self, user):
        return client_for(user)

    def test_owner_can_get_default_settings_without_creating_row(self):
        response = self._client_for(self.owner).get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "reprice_enabled": True,
                "reprice_interval_days": 7,
                "rounding_unit": 1000,
                "prices_include_tax": False,
                "default_tax_class": None,
                "free_shipping_threshold_rial": None,
            },
        )
        self.assertFalse(
            StorePricingSettings.objects.filter(store=self.store).exists()
        )

    def test_owner_can_patch_settings(self):
        response = self._client_for(self.owner).patch(
            self.url,
            {
                "reprice_enabled": False,
                "reprice_interval_days": 14,
                "rounding_unit": 500,
                "prices_include_tax": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["reprice_enabled"], False)
        self.assertEqual(response.json()["reprice_interval_days"], 14)
        self.assertEqual(response.json()["rounding_unit"], 500)
        self.assertEqual(response.json()["prices_include_tax"], True)

        row = StorePricingSettings.objects.get(store=self.store)
        self.assertFalse(row.reprice_enabled)
        self.assertEqual(row.reprice_interval_days, 14)
        self.assertEqual(row.rounding_unit, 500)
        self.assertTrue(row.prices_include_tax)

    def test_owner_can_set_default_tax_class(self):
        tax_class = make_tax_class(store=self.store)

        response = self._client_for(self.owner).patch(
            self.url,
            {"default_tax_class": tax_class.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["default_tax_class"], tax_class.pk)
        row = StorePricingSettings.objects.get(store=self.store)
        self.assertEqual(row.default_tax_class_id, tax_class.pk)

    def test_owner_can_clear_default_tax_class(self):
        tax_class = make_tax_class(store=self.store)
        StorePricingSettings.objects.create(
            store=self.store,
            default_tax_class=tax_class,
        )

        response = self._client_for(self.owner).patch(
            self.url,
            {"default_tax_class": None},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["default_tax_class"])
        row = StorePricingSettings.objects.get(store=self.store)
        self.assertIsNone(row.default_tax_class_id)

    def test_patch_creates_settings_row_when_missing(self):
        response = self._client_for(self.owner).patch(
            self.url,
            {"rounding_unit": 500},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(
            StorePricingSettings.objects.filter(store=self.store).exists()
        )

    def test_empty_patch_is_rejected(self):
        response = self._client_for(self.owner).patch(
            self.url,
            {},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_unknown_field_is_rejected(self):
        response = self._client_for(self.owner).patch(
            self.url,
            {"store": self.store.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_unknown_tax_class_is_not_found(self):
        response = self._client_for(self.owner).patch(
            self.url,
            {"default_tax_class": 999999},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "tax_class_not_found")

    def test_tax_class_from_another_store_is_not_found(self):
        _other_owner, other_store = make_store()
        tax_class = make_tax_class(store=other_store)

        response = self._client_for(self.owner).patch(
            self.url,
            {"default_tax_class": tax_class.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "tax_class_not_found")

    def test_inactive_tax_class_is_rejected(self):
        tax_class = make_tax_class(store=self.store, is_active=False)

        response = self._client_for(self.owner).patch(
            self.url,
            {"default_tax_class": tax_class.pk},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_invalid_interval_is_rejected(self):
        response = self._client_for(self.owner).patch(
            self.url,
            {"reprice_interval_days": 0},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_invalid_rounding_unit_is_rejected(self):
        response = self._client_for(self.owner).patch(
            self.url,
            {"rounding_unit": 0},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_stranger_cannot_access_store_settings_returns_404(self):
        stranger = make_user()

        response = self._client_for(stranger).get(self.url)
        self.assertEqual(response.status_code, 404)

        response = self._client_for(stranger).patch(
            self.url, {"rounding_unit": 250}, format="json"
        )
        self.assertEqual(response.status_code, 404)

    def test_member_without_pricing_permission_gets_403(self):
        member, _ = add_member(self.store, {"customers.customer.view"})

        response = self._client_for(member).get(self.url)
        self.assertEqual(response.status_code, 403)

        response = self._client_for(member).patch(
            self.url, {"rounding_unit": 250}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_member_with_view_only_can_get_but_gets_403_on_patch(self):
        viewer, _ = add_member(self.store, {"pricing.settings.view"})

        response = self._client_for(viewer).get(self.url)
        self.assertEqual(response.status_code, 200)

        response = self._client_for(viewer).patch(
            self.url, {"rounding_unit": 250}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_member_with_update_permission_can_patch(self):
        updater, _ = add_member(
            self.store,
            {"pricing.settings.view", "pricing.settings.update"},
        )

        response = self._client_for(updater).patch(
            self.url, {"rounding_unit": 250}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["rounding_unit"], 250)