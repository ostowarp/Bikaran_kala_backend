from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import ProtectedError

from apps.catalog.models import PriceHistory, PriceKind, StorePrice
from apps.pricing.models import Currency

from .base import StoreProductTestBase


class PriceModelTestBase(StoreProductTestBase):
    def setUp(self):
        super().setUp()
        self.store_product = self.offer(self.red)
        self.irr, _ = Currency.objects.get_or_create(
            code="IRR",
            defaults={"name": "Rial", "decimal_places": 0, "is_base": True},
        )
        self.tst = Currency.objects.create(
            code="TST", name="Test currency", decimal_places=2
        )

    def price(
        self, kind=PriceKind.SALE, amount="100", currency=None, store_product=None
    ):
        return StorePrice.objects.create(
            store_product=store_product or self.store_product,
            kind=kind,
            amount=Decimal(amount),
            currency=currency or self.irr,
            updated_by=self.owner,
        )

    def history(self, **values):
        data = {
            "store_product": self.store_product,
            "kind": PriceKind.SALE,
            "new_amount": Decimal("120"),
            "new_currency": self.irr,
            "changed_by": self.owner,
        }
        data.update(values)
        return PriceHistory.objects.create(**data)


class StorePriceModelTests(PriceModelTestBase):
    def test_each_kind_can_be_stored_once(self):
        for kind in PriceKind.values:
            self.price(kind=kind)
        self.assertEqual(self.store_product.prices.count(), 3)

    def test_same_kind_twice_is_rejected(self):
        self.price()
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.price(amount="200")

    def test_zero_amount_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.price(amount="0")

    def test_negative_amount_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.price(amount="-5")

    def test_same_kind_is_allowed_for_other_store_product(self):
        self.price()
        other = self.offer(self.blue)
        self.price(store_product=other)
        self.assertEqual(StorePrice.objects.filter(kind=PriceKind.SALE).count(), 2)

    def test_currency_with_price_cannot_be_deleted(self):
        self.price(currency=self.tst)
        with self.assertRaises(ProtectedError):
            self.tst.delete()

    def test_store_product_with_price_cannot_be_deleted(self):
        self.price()
        with self.assertRaises(ProtectedError):
            self.store_product.delete()


class PriceHistoryModelTests(PriceModelTestBase):
    def test_first_price_has_no_old_values(self):
        row = self.history()
        row.refresh_from_db()
        self.assertIsNone(row.old_amount)
        self.assertIsNone(row.old_currency)

    def test_old_and_new_values_are_kept(self):
        row = self.history(
            old_amount=Decimal("100"),
            old_currency=self.irr,
            new_amount=Decimal("12.5"),
            new_currency=self.tst,
        )
        row.refresh_from_db()
        self.assertEqual(row.old_amount, Decimal("100"))
        self.assertEqual(row.old_currency, self.irr)
        self.assertEqual(row.new_amount, Decimal("12.5"))
        self.assertEqual(row.new_currency, self.tst)
        self.assertEqual(row.changed_by, self.owner)

    def test_newest_row_comes_first(self):
        first = self.history()
        second = self.history(new_amount=Decimal("130"))
        self.assertEqual(list(PriceHistory.objects.all()), [second, first])

    def test_store_product_with_history_cannot_be_deleted(self):
        self.history()
        with self.assertRaises(ProtectedError):
            self.store_product.delete()

    def test_currency_with_history_cannot_be_deleted(self):
        self.history(new_currency=self.tst)
        with self.assertRaises(ProtectedError):
            self.tst.delete()

    def test_old_amount_without_old_currency_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.history(old_amount=Decimal("100"))

    def test_non_positive_new_amount_is_rejected(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.history(new_amount=Decimal("0"))