"""Free-shipping threshold on the pricing settings API and service."""

from django.test import TestCase
from django.urls import reverse

from apps.access.factories import make_store, make_user
from apps.catalog.factories import client_for
from apps.core.models import AuditLog
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.models import StorePricingSettings
from apps.pricing.store_settings.services import update_pricing_settings

MAX_OK = 10**13


class FreeThresholdServiceTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        _owner, self.store = make_store()

    def _update(self, **changes):
        return update_pricing_settings(
            actor=self.actor, store=self.store, **changes
        )

    def test_set_then_clear_threshold(self):
        row = self._update(free_shipping_threshold_rial=250000)
        self.assertEqual(row.free_shipping_threshold_rial, 250000)
        row = self._update(free_shipping_threshold_rial=None)
        self.assertIsNone(row.free_shipping_threshold_rial)

    def test_max_threshold_is_accepted(self):
        row = self._update(free_shipping_threshold_rial=MAX_OK)
        self.assertEqual(row.free_shipping_threshold_rial, MAX_OK)

    def test_zero_threshold_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            self._update(free_shipping_threshold_rial=0)

    def test_negative_threshold_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            self._update(free_shipping_threshold_rial=-1)

    def test_too_large_threshold_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            self._update(free_shipping_threshold_rial=MAX_OK + 1)

    def test_threshold_change_is_audited(self):
        self._update(free_shipping_threshold_rial=250000)
        log = AuditLog.objects.get(action="pricing.settings_updated")
        self.assertEqual(
            log.metadata["changes"]["free_shipping_threshold_rial"],
            {"from": None, "to": 250000},
        )


class FreeThresholdApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse(
            "pricing-settings-detail", kwargs={"store_id": self.store.pk}
        )

    def _patch(self, payload):
        return client_for(self.owner).patch(
            self.url, payload, format="json"
        )

    def test_owner_sets_threshold(self):
        response = self._patch({"free_shipping_threshold_rial": 500000})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["free_shipping_threshold_rial"], 500000
        )
        row = StorePricingSettings.objects.get(store=self.store)
        self.assertEqual(row.free_shipping_threshold_rial, 500000)

    def test_owner_clears_threshold_with_null(self):
        StorePricingSettings.objects.create(
            store=self.store, free_shipping_threshold_rial=500000
        )
        response = self._patch({"free_shipping_threshold_rial": None})
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["free_shipping_threshold_rial"])
        row = StorePricingSettings.objects.get(store=self.store)
        self.assertIsNone(row.free_shipping_threshold_rial)

    def test_get_shows_threshold(self):
        StorePricingSettings.objects.create(
            store=self.store, free_shipping_threshold_rial=700000
        )
        response = client_for(self.owner).get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["free_shipping_threshold_rial"], 700000
        )

    def test_zero_threshold_is_rejected(self):
        response = self._patch({"free_shipping_threshold_rial": 0})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_negative_threshold_is_rejected(self):
        response = self._patch({"free_shipping_threshold_rial": -1})
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_too_large_threshold_is_rejected(self):
        response = self._patch(
            {"free_shipping_threshold_rial": MAX_OK + 1}
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("error", response.json())

    def test_text_threshold_is_rejected(self):
        response = self._patch({"free_shipping_threshold_rial": "abc"})
        self.assertEqual(response.status_code, 400)

    def test_threshold_patch_is_audited(self):
        response = self._patch({"free_shipping_threshold_rial": 500000})
        self.assertEqual(response.status_code, 200)
        log = AuditLog.objects.get(action="pricing.settings_updated")
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(
            log.metadata["changes"]["free_shipping_threshold_rial"],
            {"from": None, "to": 500000},
        )