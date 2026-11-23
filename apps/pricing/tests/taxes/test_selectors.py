from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_store
from apps.pricing.exceptions import PricingValidationError, TaxClassNotFoundError
from apps.pricing.factories import make_tax_class, make_tax_rate
from apps.pricing.taxes.selectors import (
    IN_STORE,
    ONLINE,
    get_current_tax_rate,
    get_store_tax_class,
    list_tax_classes,
    list_tax_rates,
)


class GetCurrentTaxRateTests(TestCase):
    def test_none_without_rates(self):
        tax_class = make_tax_class()
        self.assertIsNone(get_current_tax_rate(tax_class, IN_STORE))
        self.assertIsNone(get_current_tax_rate(tax_class, ONLINE))

    def test_returns_latest_started_rate(self):
        tax_class = make_tax_class()
        now = timezone.now()
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("8"),
            rate_percent_online=Decimal("9"),
            effective_from=now - timedelta(days=2),
        )
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("10"),
            rate_percent_online=Decimal("11"),
            effective_from=now - timedelta(days=1),
        )
        self.assertEqual(get_current_tax_rate(tax_class, IN_STORE), Decimal("10"))
        self.assertEqual(get_current_tax_rate(tax_class, ONLINE), Decimal("11"))

    def test_ignores_future_rate(self):
        tax_class = make_tax_class()
        now = timezone.now()
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("10"),
            effective_from=now - timedelta(days=1),
        )
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("12"),
            effective_from=now + timedelta(days=1),
        )
        self.assertEqual(get_current_tax_rate(tax_class, IN_STORE), Decimal("10"))

    def test_at_parameter_looks_into_past_and_future(self):
        tax_class = make_tax_class()
        now = timezone.now()
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("9"),
            effective_from=now - timedelta(days=2),
        )
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("10"),
            effective_from=now - timedelta(days=1),
        )
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("12"),
            effective_from=now + timedelta(days=1),
        )
        self.assertEqual(
            get_current_tax_rate(tax_class, IN_STORE, at=now - timedelta(hours=36)),
            Decimal("9"),
        )
        self.assertEqual(
            get_current_tax_rate(tax_class, IN_STORE, at=now + timedelta(days=2)),
            Decimal("12"),
        )
        self.assertIsNone(
            get_current_tax_rate(tax_class, IN_STORE, at=now - timedelta(days=3))
        )

    def test_rates_are_per_class(self):
        first = make_tax_class()
        second = make_tax_class()
        make_tax_rate(tax_class=first, rate_percent_in_store=Decimal("10"))
        make_tax_rate(tax_class=second, rate_percent_in_store=Decimal("5"))
        self.assertEqual(get_current_tax_rate(first, IN_STORE), Decimal("10"))
        self.assertEqual(get_current_tax_rate(second, IN_STORE), Decimal("5"))

    def test_zero_rate_is_returned_not_none(self):
        exempt = make_tax_class(name="معاف")
        make_tax_rate(
            tax_class=exempt,
            rate_percent_in_store=Decimal("0"),
            rate_percent_online=Decimal("0"),
        )
        for channel in (IN_STORE, ONLINE):
            with self.subTest(channel=channel):
                result = get_current_tax_rate(exempt, channel)
                self.assertIsNotNone(result)
                self.assertEqual(result, Decimal("0"))

    def test_channels_return_their_own_percent(self):
        tax_class = make_tax_class()
        make_tax_rate(
            tax_class=tax_class,
            rate_percent_in_store=Decimal("9"),
            rate_percent_online=Decimal("10"),
        )
        self.assertEqual(get_current_tax_rate(tax_class, IN_STORE), Decimal("9"))
        self.assertEqual(get_current_tax_rate(tax_class, ONLINE), Decimal("10"))

    def test_invalid_channel_is_rejected(self):
        tax_class = make_tax_class()
        make_tax_rate(tax_class=tax_class)
        for channel in ("offline", "IN_STORE", "", None, ["online"]):
            with self.subTest(channel=channel):
                with self.assertRaises(PricingValidationError):
                    get_current_tax_rate(tax_class, channel)


class ListSelectorsTests(TestCase):
    def test_list_tax_classes_only_for_given_store(self):
        _owner_1, store_1 = make_store()
        _owner_2, store_2 = make_store()
        mine = make_tax_class(store=store_1)
        make_tax_class(store=store_2)
        self.assertEqual(list(list_tax_classes(store_1)), [mine])

    def test_list_can_exclude_inactive(self):
        _owner, store = make_store()
        active = make_tax_class(store=store, name="فعال")
        inactive = make_tax_class(store=store, name="غیرفعال", is_active=False)
        self.assertEqual(set(list_tax_classes(store)), {active, inactive})
        self.assertEqual(list(list_tax_classes(store, include_inactive=False)), [active])

    def test_list_tax_rates_newest_first_and_only_for_class(self):
        tax_class = make_tax_class()
        other = make_tax_class()
        now = timezone.now()
        old = make_tax_rate(tax_class=tax_class, effective_from=now - timedelta(hours=2))
        new = make_tax_rate(tax_class=tax_class, effective_from=now - timedelta(hours=1))
        make_tax_rate(tax_class=other)
        self.assertEqual(list(list_tax_rates(tax_class)), [new, old])


class GetStoreTaxClassTests(TestCase):
    def test_returns_own_class(self):
        _owner, store = make_store()
        tax_class = make_tax_class(store=store)
        self.assertEqual(get_store_tax_class(store, tax_class.pk), tax_class)

    def test_other_store_class_is_not_found(self):
        _owner_1, store_1 = make_store()
        _owner_2, store_2 = make_store()
        foreign = make_tax_class(store=store_2)
        with self.assertRaises(TaxClassNotFoundError):
            get_store_tax_class(store_1, foreign.pk)

    def test_missing_or_invalid_id_is_not_found(self):
        _owner, store = make_store()
        for value in (999999999, "abc", None):
            with self.subTest(tax_class_id=value):
                with self.assertRaises(TaxClassNotFoundError):
                    get_store_tax_class(store, value)