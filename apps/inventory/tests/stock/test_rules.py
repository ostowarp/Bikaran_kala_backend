from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.inventory.stock.rules import (
    MAX_QUANTITY,
    MAX_REASON_LENGTH,
    StockRuleError,
    clean_change,
    clean_reason,
    validate_owner_for_warehouse,
)


class CleanReasonTests(SimpleTestCase):
    def test_trims_and_collapses_spaces(self):
        self.assertEqual(clean_reason("  شمارش   مجدد\t\n انبار "), "شمارش مجدد انبار")

    def test_empty_is_allowed_by_default(self):
        for value in (None, "", "   "):
            with self.subTest(value=value):
                self.assertEqual(clean_reason(value), "")

    def test_empty_is_rejected_when_minimum_is_set(self):
        with self.assertRaises(StockRuleError):
            clean_reason("   ", min_length=5)

    def test_short_text_is_rejected(self):
        with self.assertRaises(StockRuleError):
            clean_reason("abcd", min_length=5)

    def test_minimum_length_is_allowed(self):
        self.assertEqual(clean_reason("abcde", min_length=5), "abcde")

    def test_minimum_counts_after_cleaning(self):
        with self.assertRaises(StockRuleError):
            clean_reason("  ab   cd  ", min_length=6)

    def test_max_length_is_allowed_and_one_more_is_rejected(self):
        self.assertEqual(len(clean_reason("a" * MAX_REASON_LENGTH)), MAX_REASON_LENGTH)
        with self.assertRaises(StockRuleError):
            clean_reason("a" * (MAX_REASON_LENGTH + 1))


class CleanChangeTests(SimpleTestCase):
    def test_accepts_positive_and_negative(self):
        self.assertEqual(clean_change(5, allows_decimal=False), Decimal("5"))
        self.assertEqual(clean_change(-5, allows_decimal=False), Decimal("-5"))

    def test_accepts_text_and_strips_it(self):
        self.assertEqual(clean_change(" 7 ", allows_decimal=False), Decimal("7"))

    def test_result_has_three_decimal_places(self):
        self.assertEqual(str(clean_change(5, allows_decimal=False)), "5.000")
        self.assertEqual(str(clean_change("2.5", allows_decimal=True)), "2.500")

    def test_accepts_float_when_decimal_is_allowed(self):
        self.assertEqual(clean_change(2.5, allows_decimal=True), Decimal("2.5"))

    def test_zero_is_rejected(self):
        for value in (0, "0", "0.000", "-0"):
            with self.subTest(value=value):
                with self.assertRaises(StockRuleError):
                    clean_change(value, allows_decimal=True)

    def test_not_a_number_is_rejected(self):
        for value in ("abc", "", None, True, "NaN", "Infinity", "1_000", "1,5"):
            with self.subTest(value=value):
                with self.assertRaises(StockRuleError):
                    clean_change(value, allows_decimal=True)

    def test_more_than_three_decimal_places_is_rejected(self):
        with self.assertRaises(StockRuleError):
            clean_change("1.2345", allows_decimal=True)

    def test_trailing_zeros_are_not_extra_places(self):
        self.assertEqual(clean_change("1.2500", allows_decimal=True), Decimal("1.25"))

    def test_max_quantity_is_allowed_and_above_is_rejected(self):
        self.assertEqual(clean_change(MAX_QUANTITY, allows_decimal=True), MAX_QUANTITY)
        self.assertEqual(clean_change(-MAX_QUANTITY, allows_decimal=True), -MAX_QUANTITY)
        for value in ("1000000000", "-1000000000", "1E+999999"):
            with self.subTest(value=value):
                with self.assertRaises(StockRuleError):
                    clean_change(value, allows_decimal=True)

    def test_whole_numbers_only_when_decimal_is_not_allowed(self):
        with self.assertRaises(StockRuleError):
            clean_change("2.5", allows_decimal=False)
        self.assertEqual(clean_change("2.000", allows_decimal=False), Decimal("2"))


class OwnerForWarehouseTests(SimpleTestCase):
    def setUp(self):
        self.store = SimpleNamespace(pk=1)
        self.other_store = SimpleNamespace(pk=2)
        self.central = SimpleNamespace(store_id=None)
        self.own = SimpleNamespace(store_id=1)

    def test_platform_goods_in_central_warehouse(self):
        validate_owner_for_warehouse(None, self.central)

    def test_platform_goods_in_seller_warehouse_is_rejected(self):
        with self.assertRaises(StockRuleError):
            validate_owner_for_warehouse(None, self.own)

    def test_seller_goods_in_own_warehouse(self):
        validate_owner_for_warehouse(self.store, self.own)

    def test_seller_goods_in_central_warehouse(self):
        validate_owner_for_warehouse(self.store, self.central)

    def test_seller_goods_in_other_sellers_warehouse_is_rejected(self):
        with self.assertRaises(StockRuleError):
            validate_owner_for_warehouse(self.other_store, self.own)