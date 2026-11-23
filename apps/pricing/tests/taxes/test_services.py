from datetime import datetime, timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_store, make_user
from apps.core.models import AuditLog
from apps.pricing.exceptions import (
    PricingValidationError,
    TaxClassAlreadyExistsError,
    TaxRateConflictError,
)
from apps.pricing.factories import make_tax_class, make_tax_rate
from apps.pricing.models import StorePricingSettings, TaxClass, TaxRate
from apps.pricing.taxes.selectors import IN_STORE, ONLINE, get_current_tax_rate
from apps.pricing.taxes.services import (
    create_tax_class,
    record_tax_rate,
    update_tax_class,
)


class CreateTaxClassTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        _owner, self.store = make_store()

    def _create(self, **overrides):
        values = {"name": "موبایل‌فروش", "description": "گوشی و لوازم جانبی"}
        values.update(overrides)
        return create_tax_class(actor=self.actor, store=self.store, **values)

    def test_creates_class_and_writes_audit(self):
        tax_class = self._create()
        self.assertEqual(tax_class.store, self.store)
        self.assertEqual(tax_class.name, "موبایل‌فروش")
        self.assertTrue(tax_class.is_active)
        log = AuditLog.objects.get(action="pricing.tax_class_created")
        self.assertEqual(log.actor, self.actor)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, "pricing.taxclass")
        self.assertEqual(log.target_id, str(tax_class.pk))
        self.assertEqual(log.metadata["name"], "موبایل‌فروش")

    def test_name_is_trimmed(self):
        self.assertEqual(self._create(name="  معاف  ").name, "معاف")

    def test_duplicate_name_in_same_store_is_rejected(self):
        self._create(name="معاف")
        with self.assertRaises(TaxClassAlreadyExistsError):
            self._create(name="معاف")
        self.assertEqual(TaxClass.objects.filter(store=self.store).count(), 1)

    def test_same_name_in_other_store_is_allowed(self):
        self._create(name="معاف")
        _owner, other_store = make_store()
        other = create_tax_class(actor=self.actor, store=other_store, name="معاف")
        self.assertEqual(other.store, other_store)

    def test_invalid_values_are_rejected(self):
        bad_inputs = [
            {"name": ""},
            {"name": "   "},
            {"name": "x" * 101},
            {"name": 123},
            {"description": "x" * 256},
            {"description": 5},
            {"is_active": "yes"},
        ]
        for overrides in bad_inputs:
            with self.subTest(overrides=overrides):
                with self.assertRaises(PricingValidationError):
                    self._create(**overrides)
        self.assertFalse(TaxClass.objects.filter(store=self.store).exists())


class UpdateTaxClassTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        _owner, self.store = make_store()
        self.tax_class = make_tax_class(store=self.store, name="قدیمی")

    def test_updates_fields_and_writes_audit(self):
        result = update_tax_class(
            actor=self.actor,
            tax_class=self.tax_class,
            name="جدید",
            description="توضیح",
            is_active=False,
        )
        self.assertEqual(result.name, "جدید")
        self.assertEqual(result.description, "توضیح")
        self.assertFalse(result.is_active)
        log = AuditLog.objects.get(action="pricing.tax_class_updated")
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.metadata["changes"]["name"]["from"], "قدیمی")
        self.assertEqual(log.metadata["changes"]["name"]["to"], "جدید")
        self.assertIn("is_active", log.metadata["changes"])

    def test_unchanged_values_write_no_audit(self):
        update_tax_class(actor=self.actor, tax_class=self.tax_class, name="قدیمی")
        self.assertFalse(
            AuditLog.objects.filter(action="pricing.tax_class_updated").exists()
        )

    def test_rename_to_existing_name_in_same_store_is_rejected(self):
        make_tax_class(store=self.store, name="دوم")
        with self.assertRaises(TaxClassAlreadyExistsError):
            update_tax_class(actor=self.actor, tax_class=self.tax_class, name="دوم")
        self.tax_class.refresh_from_db()
        self.assertEqual(self.tax_class.name, "قدیمی")

    def test_rename_to_name_used_in_other_store_is_allowed(self):
        _owner, other_store = make_store()
        make_tax_class(store=other_store, name="مشترک")
        result = update_tax_class(
            actor=self.actor, tax_class=self.tax_class, name="مشترک"
        )
        self.assertEqual(result.name, "مشترک")

    def test_unknown_fields_are_rejected(self):
        for changes in ({"store": 1}, {"id": 5}, {"unknown": 1}):
            with self.subTest(changes=changes):
                with self.assertRaises(PricingValidationError):
                    update_tax_class(
                        actor=self.actor, tax_class=self.tax_class, **changes
                    )

    def test_default_tax_class_cannot_be_deactivated(self):
        StorePricingSettings.objects.create(
            store=self.store, default_tax_class=self.tax_class
        )
        with self.assertRaises(PricingValidationError):
            update_tax_class(
                actor=self.actor, tax_class=self.tax_class, is_active=False
            )
        self.tax_class.refresh_from_db()
        self.assertTrue(self.tax_class.is_active)

    def test_non_default_class_can_be_deactivated(self):
        other = make_tax_class(store=self.store, name="پیش‌فرض")
        StorePricingSettings.objects.create(store=self.store, default_tax_class=other)
        result = update_tax_class(
            actor=self.actor, tax_class=self.tax_class, is_active=False
        )
        self.assertFalse(result.is_active)

    def test_invalid_values_are_rejected(self):
        for changes in ({"name": ""}, {"description": "x" * 256}, {"is_active": "no"}):
            with self.subTest(changes=changes):
                with self.assertRaises(PricingValidationError):
                    update_tax_class(
                        actor=self.actor, tax_class=self.tax_class, **changes
                    )


class RecordTaxRateTests(TestCase):
    def setUp(self):
        self.actor = make_user()
        _owner, self.store = make_store()
        self.tax_class = make_tax_class(store=self.store)

    def _record(self, in_store, online=None, **kwargs):
        return record_tax_rate(
            actor=self.actor,
            tax_class=self.tax_class,
            rate_percent_in_store=in_store,
            rate_percent_online=online,
            **kwargs,
        )

    def _audit(self):
        return AuditLog.objects.get(action="pricing.tax_rate_recorded")

    def test_records_both_percents_and_writes_audit(self):
        rate = self._record(Decimal("9"), Decimal("10"))
        self.assertEqual(rate.rate_percent_in_store, Decimal("9"))
        self.assertEqual(rate.rate_percent_online, Decimal("10"))
        self.assertEqual(rate.created_by, self.actor)
        self.assertEqual(rate.tax_class, self.tax_class)
        log = self._audit()
        self.assertEqual(log.actor, self.actor)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, "pricing.taxrate")
        self.assertEqual(Decimal(log.metadata["in_store"]), Decimal("9"))
        self.assertEqual(Decimal(log.metadata["online"]), Decimal("10"))
        self.assertFalse(log.metadata["online_defaulted"])
        self.assertIsNone(log.metadata["previous_in_store"])
        self.assertIsNone(log.metadata["previous_online"])

    def test_online_defaults_to_in_store(self):
        rate = self._record(Decimal("9"))
        self.assertEqual(rate.rate_percent_online, Decimal("9"))
        self.assertTrue(self._audit().metadata["online_defaulted"])

    def test_zero_rate_means_exempt(self):
        self._record(Decimal("0"))
        self.assertEqual(get_current_tax_rate(self.tax_class, IN_STORE), Decimal("0"))
        self.assertEqual(get_current_tax_rate(self.tax_class, ONLINE), Decimal("0"))

    def test_boundary_values_are_accepted(self):
        now = timezone.now()
        self._record(Decimal("0"), Decimal("100"), effective_from=now - timedelta(days=2))
        self._record(Decimal("100"), Decimal("0"), effective_from=now - timedelta(days=1))
        self.assertEqual(TaxRate.objects.filter(tax_class=self.tax_class).count(), 2)

    def test_invalid_in_store_percents_are_rejected(self):
        bad_values = ["abc", "NaN", "Infinity", -1, "100.01", "10.123", True, None]
        for value in bad_values:
            with self.subTest(in_store=value):
                with self.assertRaises(PricingValidationError):
                    self._record(value)
        self.assertFalse(TaxRate.objects.filter(tax_class=self.tax_class).exists())

    def test_invalid_online_percents_are_rejected(self):
        for value in ["abc", "-1", "100.01", "10.123"]:
            with self.subTest(online=value):
                with self.assertRaises(PricingValidationError):
                    self._record(Decimal("10"), value)
        self.assertFalse(TaxRate.objects.filter(tax_class=self.tax_class).exists())

    def test_same_time_is_rejected(self):
        moment = timezone.now() - timedelta(hours=1)
        make_tax_rate(tax_class=self.tax_class, effective_from=moment)
        with self.assertRaises(TaxRateConflictError):
            self._record(Decimal("10"), effective_from=moment)

    def test_naive_time_is_rejected(self):
        with self.assertRaises(PricingValidationError):
            self._record(Decimal("10"), effective_from=datetime(2030, 1, 1))

    def test_default_time_makes_rate_current(self):
        self._record(Decimal("9"), Decimal("10"))
        self.assertEqual(get_current_tax_rate(self.tax_class, IN_STORE), Decimal("9"))
        self.assertEqual(get_current_tax_rate(self.tax_class, ONLINE), Decimal("10"))

    def test_future_rate_is_saved_but_not_current(self):
        now = timezone.now()
        self._record(Decimal("12"), effective_from=now + timedelta(days=1))
        self.assertIsNone(get_current_tax_rate(self.tax_class, IN_STORE))
        self.assertEqual(
            get_current_tax_rate(self.tax_class, IN_STORE, at=now + timedelta(days=2)),
            Decimal("12"),
        )

    def test_inactive_class_is_rejected(self):
        inactive = make_tax_class(store=self.store, name="غیرفعال", is_active=False)
        with self.assertRaises(PricingValidationError):
            record_tax_rate(
                actor=self.actor, tax_class=inactive, rate_percent_in_store=Decimal("5")
            )
        self.assertFalse(TaxRate.objects.filter(tax_class=inactive).exists())

    def test_audit_keeps_previous_percents(self):
        make_tax_rate(
            tax_class=self.tax_class,
            rate_percent_in_store=Decimal("8"),
            rate_percent_online=Decimal("9"),
        )
        self._record(Decimal("10"), Decimal("11"))
        log = self._audit()
        self.assertEqual(Decimal(log.metadata["previous_in_store"]), Decimal("8"))
        self.assertEqual(Decimal(log.metadata["previous_online"]), Decimal("9"))

    def test_large_change_is_allowed_without_guard(self):
        make_tax_rate(tax_class=self.tax_class, rate_percent_in_store=Decimal("10"))
        self._record(Decimal("50"))
        self.assertEqual(get_current_tax_rate(self.tax_class, IN_STORE), Decimal("50"))