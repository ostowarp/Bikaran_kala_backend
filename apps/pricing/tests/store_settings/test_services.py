from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.core.models import AuditLog
from apps.pricing.exceptions import PricingValidationError
from apps.pricing.factories import make_tax_class
from apps.pricing.models import StorePricingSettings
from apps.pricing.store_settings.selectors import get_pricing_settings
from apps.pricing.store_settings.services import update_pricing_settings


class UpdatePricingSettingsTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        _owner, self.store = make_store()

    def _update(self, **changes):
        return update_pricing_settings(actor=self.actor, store=self.store, **changes)

    def _audits(self):
        return AuditLog.objects.filter(action="pricing.settings_updated")

    def test_first_update_creates_row_and_writes_audit(self):
        row = self._update(reprice_enabled=False, reprice_interval_days=14)
        self.assertEqual(
            StorePricingSettings.objects.filter(store=self.store).count(), 1
        )
        self.assertFalse(row.reprice_enabled)
        self.assertEqual(row.reprice_interval_days, 14)
        log = self._audits().get()
        self.assertEqual(log.actor, self.actor)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, "pricing.storepricingsettings")
        self.assertEqual(log.target_id, str(row.pk))
        self.assertEqual(
            log.metadata["changes"]["reprice_interval_days"], {"from": 7, "to": 14}
        )

    def test_updates_all_fields(self):
        tax_class = make_tax_class(store=self.store)
        self._update(
            reprice_enabled=False,
            reprice_interval_days=30,
            rounding_unit=500,
            prices_include_tax=True,
            default_tax_class=tax_class,
        )
        row = StorePricingSettings.objects.get(store=self.store)
        self.assertFalse(row.reprice_enabled)
        self.assertEqual(row.reprice_interval_days, 30)
        self.assertEqual(row.rounding_unit, 500)
        self.assertTrue(row.prices_include_tax)
        self.assertEqual(row.default_tax_class, tax_class)

    def test_unchanged_values_write_no_audit(self):
        self._update(reprice_interval_days=7, rounding_unit=1000)
        self.assertFalse(self._audits().exists())

    def test_audit_contains_only_changed_fields(self):
        self._update(reprice_interval_days=14, rounding_unit=1000)
        changes = self._audits().get().metadata["changes"]
        self.assertEqual(set(changes), {"reprice_interval_days"})

    def test_boundary_values_are_accepted(self):
        self._update(reprice_interval_days=1, rounding_unit=1)
        self._update(reprice_interval_days=365, rounding_unit=1_000_000)
        row = StorePricingSettings.objects.get(store=self.store)
        self.assertEqual(row.reprice_interval_days, 365)
        self.assertEqual(row.rounding_unit, 1_000_000)

    def test_invalid_values_are_rejected(self):
        bad_inputs = [
            {"reprice_enabled": "yes"},
            {"reprice_enabled": 1},
            {"reprice_interval_days": 0},
            {"reprice_interval_days": 366},
            {"reprice_interval_days": "7"},
            {"reprice_interval_days": True},
            {"reprice_interval_days": 7.5},
            {"rounding_unit": 0},
            {"rounding_unit": 1_000_001},
            {"rounding_unit": "1000"},
            {"rounding_unit": False},
            {"prices_include_tax": "no"},
            {"default_tax_class": 5},
        ]
        for changes in bad_inputs:
            with self.subTest(changes=changes):
                with self.assertRaises(PricingValidationError):
                    self._update(**changes)
        self.assertFalse(self._audits().exists())

    def test_failed_validation_creates_no_row(self):
        with self.assertRaises(PricingValidationError):
            self._update(reprice_enabled=False, rounding_unit=0)
        self.assertFalse(StorePricingSettings.objects.filter(store=self.store).exists())

    def test_unknown_fields_are_rejected(self):
        for changes in (
            {"id": 5},
            {"unknown": 1},
            {"default_tax_class_id": 1},
        ):
            with self.subTest(changes=changes):
                with self.assertRaises(PricingValidationError):
                    self._update(**changes)

    def test_default_tax_class_from_other_store_is_rejected(self):
        _owner, other_store = make_store()
        foreign = make_tax_class(store=other_store)
        with self.assertRaises(PricingValidationError):
            self._update(default_tax_class=foreign)
        self.assertFalse(StorePricingSettings.objects.filter(store=self.store).exists())

    def test_inactive_default_tax_class_is_rejected(self):
        inactive = make_tax_class(store=self.store, is_active=False)
        with self.assertRaises(PricingValidationError):
            self._update(default_tax_class=inactive)

    def test_default_tax_class_can_be_cleared(self):
        tax_class = make_tax_class(store=self.store)
        self._update(default_tax_class=tax_class)
        row = self._update(default_tax_class=None)
        self.assertIsNone(row.default_tax_class)
        log = self._audits().order_by("-id").first()
        self.assertEqual(
            log.metadata["changes"]["default_tax_class"],
            {"from": tax_class.pk, "to": None},
        )

    def test_default_tax_class_rejects_non_tax_class_value(self):
        for value in ("1", object()):
            with self.subTest(value=value):
                with self.assertRaises(PricingValidationError):
                    self._update(default_tax_class=value)

    def test_settings_are_per_store(self):
        _owner, other_store = make_store()
        self._update(rounding_unit=500)
        other = get_pricing_settings(other_store)
        self.assertIsNone(other.pk)
        self.assertEqual(other.rounding_unit, 1000)