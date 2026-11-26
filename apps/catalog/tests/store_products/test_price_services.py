from decimal import Decimal

from apps.catalog.exceptions import CatalogItemNotFoundError, CatalogValidationError
from apps.catalog.models import PriceHistory, PriceKind, StorePrice, StoreProduct
from apps.pricing.models import Currency

from .price_base import PriceTestBase


class SetPriceTests(PriceTestBase):
    def test_first_price_creates_price_and_history(self):
        price = self.put("100")
        self.assertEqual(price.amount, Decimal("100"))
        self.assertEqual(StorePrice.objects.count(), 1)
        row = PriceHistory.objects.get()
        self.assertIsNone(row.old_amount)
        self.assertIsNone(row.old_currency)
        self.assertEqual(row.new_amount, Decimal("100"))
        self.assertEqual(row.new_currency, self.whole)
        self.assertEqual(row.changed_by, self.owner)
        self.assertEqual(row.kind, PriceKind.SALE)

    def test_changing_amount_updates_price_and_adds_history(self):
        self.put("100")
        price = self.put("120")
        self.assertEqual(StorePrice.objects.count(), 1)
        self.assertEqual(price.amount, Decimal("120"))
        self.assertEqual(PriceHistory.objects.count(), 2)
        newest = PriceHistory.objects.first()
        self.assertEqual(newest.old_amount, Decimal("100"))
        self.assertEqual(newest.old_currency, self.whole)
        self.assertEqual(newest.new_amount, Decimal("120"))

    def test_changing_currency_only_adds_history(self):
        self.put("100", currency=self.whole)
        self.put("100", currency=self.cents)
        self.assertEqual(PriceHistory.objects.count(), 2)
        self.assertEqual(StorePrice.objects.get().currency, self.cents)

    def test_same_values_add_no_history(self):
        self.put("100")
        self.put("100")
        self.assertEqual(PriceHistory.objects.count(), 1)

    def test_same_value_in_other_format_adds_no_history(self):
        self.put("10.5", currency=self.cents)
        self.put("10.50", currency=self.cents)
        self.assertEqual(PriceHistory.objects.count(), 1)

    def test_kinds_are_independent(self):
        self.put("100", kind=PriceKind.SALE)
        self.put("80", kind=PriceKind.PURCHASE)
        self.assertEqual(StorePrice.objects.count(), 2)
        self.assertEqual(PriceHistory.objects.count(), 2)

    def test_trailing_zero_decimals_are_accepted(self):
        price = self.put("100.00", currency=self.whole)
        self.assertEqual(price.amount, Decimal("100"))

    def test_inactive_store_product_can_be_priced(self):
        StoreProduct.objects.filter(pk=self.store_product.pk).update(is_active=False)
        self.put("100")
        self.assertEqual(StorePrice.objects.count(), 1)


class SetPriceValidationTests(PriceTestBase):
    def assert_rejected(self, **overrides):
        with self.assertRaises(CatalogValidationError):
            self.put(**overrides)
        self.assertEqual(StorePrice.objects.count(), 0)
        self.assertEqual(PriceHistory.objects.count(), 0)

    def test_zero_amount_is_rejected(self):
        self.assert_rejected(amount="0")

    def test_negative_amount_is_rejected(self):
        self.assert_rejected(amount="-5")

    def test_non_numeric_or_non_finite_amount_is_rejected(self):
        for bad in ["abc", "", "NaN", "Infinity", "-Infinity", None]:
            with self.subTest(amount=bad):
                self.assert_rejected(amount=bad)

    def test_too_many_decimals_for_currency_is_rejected(self):
        self.assert_rejected(amount="10.5", currency=self.whole)
        self.assert_rejected(amount="10.555", currency=self.cents)

    def test_too_many_integer_digits_is_rejected(self):
        self.assert_rejected(amount="100000000000000")
        price = self.put("99999999999999")
        self.assertEqual(price.amount, Decimal("99999999999999"))

    def test_inactive_currency_is_rejected(self):
        off = Currency.objects.create(
            code="OFF", name="Off currency", decimal_places=2, is_active=False
        )
        self.assert_rejected(currency=off)

    def test_unknown_kind_is_rejected(self):
        self.assert_rejected(kind="retail")

    def test_store_product_of_other_store_is_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            self.put(store=self.other_store)
        self.assertEqual(StorePrice.objects.count(), 0)
        self.assertEqual(PriceHistory.objects.count(), 0)

    def test_failed_change_keeps_old_price_and_history(self):
        self.put("100")
        with self.assertRaises(CatalogValidationError):
            self.put("0")
        self.assertEqual(StorePrice.objects.get().amount, Decimal("100"))
        self.assertEqual(PriceHistory.objects.count(), 1)