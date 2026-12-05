from decimal import Decimal
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.inventory.transfers import rules


def wh(pk, store_id=None):
    return SimpleNamespace(pk=pk, store_id=store_id)


def store(pk):
    return SimpleNamespace(pk=pk)


class CleanTextTests(SimpleTestCase):
    def test_trims_and_collapses_spaces(self):
        self.assertEqual(rules.clean_text("  الف    ب  "), "الف ب")

    def test_none_becomes_empty(self):
        self.assertEqual(rules.clean_text(None), "")

    def test_too_long_is_rejected(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_text("x" * 201)

    def test_max_length_is_allowed(self):
        self.assertEqual(len(rules.clean_text("x" * 200)), 200)

    def test_too_short_is_rejected(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_text("abc", min_length=5)


class DiscrepancyNoteTests(SimpleTestCase):
    def test_required_when_discrepancy(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_discrepancy_note("", has_discrepancy=True)
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_discrepancy_note("abcd", has_discrepancy=True)

    def test_accepted_when_discrepancy_and_long_enough(self):
        text = rules.clean_discrepancy_note("abcde", has_discrepancy=True)
        self.assertEqual(text, "abcde")

    def test_optional_without_discrepancy(self):
        self.assertEqual(
            rules.clean_discrepancy_note("", has_discrepancy=False), ""
        )


class CleanQuantityTests(SimpleTestCase):
    def test_whole_number_is_quantized(self):
        value = rules.clean_quantity("2", allows_decimal=False)
        self.assertEqual(value, Decimal("2.000"))
        self.assertEqual(value.as_tuple().exponent, -3)

    def test_decimal_allowed(self):
        self.assertEqual(
            rules.clean_quantity("1.5", allows_decimal=True), Decimal("1.500")
        )

    def test_decimal_rejected_without_unit(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_quantity("1.5", allows_decimal=False)

    def test_zero_rejected_by_default(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_quantity("0", allows_decimal=True)

    def test_zero_allowed_when_asked(self):
        self.assertEqual(
            rules.clean_quantity("0", allows_decimal=True, allow_zero=True),
            Decimal("0.000"),
        )

    def test_negative_rejected_in_both_modes(self):
        for allow_zero in (False, True):
            with self.subTest(allow_zero=allow_zero):
                with self.assertRaises(rules.TransferRuleError):
                    rules.clean_quantity(
                        "-1", allows_decimal=True, allow_zero=allow_zero
                    )

    def test_too_many_decimal_places(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_quantity("0.0001", allows_decimal=True)

    def test_over_max_rejected(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.clean_quantity("1000000000", allows_decimal=True)

    def test_garbage_rejected(self):
        for bad in ("abc", "NaN", "1_0", True, ""):
            with self.subTest(bad=bad):
                with self.assertRaises(rules.TransferRuleError):
                    rules.clean_quantity(bad, allows_decimal=True)


class ReceivedQuantityTests(SimpleTestCase):
    def test_between_zero_and_sent_is_ok(self):
        for received in ("0", "48", "50"):
            with self.subTest(received=received):
                rules.validate_received_quantity(
                    Decimal(received), Decimal("50")
                )

    def test_more_than_sent_rejected(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.validate_received_quantity(Decimal("52"), Decimal("50"))

    def test_negative_rejected(self):
        with self.assertRaises(rules.TransferRuleError):
            rules.validate_received_quantity(Decimal("-1"), Decimal("50"))


class LinesTests(SimpleTestCase):
    def test_line_count_limits(self):
        rules.validate_line_count(1)
        rules.validate_line_count(100)
        for bad in (0, 101):
            with self.subTest(count=bad):
                with self.assertRaises(rules.TransferRuleError):
                    rules.validate_line_count(bad)

    def test_duplicate_variants_rejected(self):
        rules.validate_unique_variants([1, 2, 3])
        with self.assertRaises(rules.TransferRuleError):
            rules.validate_unique_variants([1, 2, 1])


class KindTests(SimpleTestCase):
    def test_instant_kinds(self):
        self.assertTrue(rules.is_instant_kind("seller_internal"))
        self.assertTrue(rules.is_instant_kind("platform_internal"))
        self.assertFalse(rules.is_instant_kind("seller_to_platform"))
        self.assertFalse(rules.is_instant_kind("return_to_seller"))


class WarehousesForKindTests(SimpleTestCase):
    def check(self, kind, source, target, owner):
        rules.validate_warehouses_for_kind(kind, source, target, owner)

    def fails(self, kind, source, target, owner):
        with self.assertRaises(rules.TransferRuleError):
            rules.validate_warehouses_for_kind(kind, source, target, owner)

    def test_same_warehouse_rejected(self):
        self.fails("seller_internal", wh(1, 5), wh(1, 5), store(5))

    def test_seller_internal(self):
        self.check("seller_internal", wh(1, 5), wh(2, 5), store(5))
        self.fails("seller_internal", wh(1, 5), wh(2, 6), store(5))
        self.fails("seller_internal", wh(1, 5), wh(2, 5), None)

    def test_platform_internal(self):
        self.check("platform_internal", wh(1), wh(2), None)
        self.fails("platform_internal", wh(1), wh(2), store(5))
        self.fails("platform_internal", wh(1), wh(2, 5), None)

    def test_seller_to_platform(self):
        self.check("seller_to_platform", wh(1, 5), wh(2), store(5))
        self.fails("seller_to_platform", wh(1), wh(2, 5), store(5))
        self.fails("seller_to_platform", wh(1, 6), wh(2), store(5))
        self.fails("seller_to_platform", wh(1, 5), wh(2), None)

    def test_return_to_seller(self):
        self.check("return_to_seller", wh(1), wh(2, 5), store(5))
        self.fails("return_to_seller", wh(1, 5), wh(2), store(5))
        self.fails("return_to_seller", wh(1), wh(2, 6), store(5))
        self.fails("return_to_seller", wh(1), wh(2, 5), None)

    def test_unknown_kind_is_a_programming_error(self):
        with self.assertRaises(ValueError) as ctx:
            rules.validate_warehouses_for_kind("bogus", wh(1), wh(2), None)
        self.assertNotIsInstance(ctx.exception, rules.TransferRuleError)


class TransitionTests(SimpleTestCase):
    def test_allowed_path(self):
        for current, target in (
            ("requested", "approved"),
            ("requested", "rejected"),
            ("requested", "cancelled"),
            ("approved", "shipped"),
            ("shipped", "received"),
        ):
            with self.subTest(current=current, target=target):
                rules.validate_transition(current, target)

    def test_forbidden_moves(self):
        for current, target in (
            ("approved", "rejected"),
            ("approved", "cancelled"),
            ("shipped", "cancelled"),
            ("requested", "shipped"),
            ("received", "requested"),
            ("rejected", "approved"),
            ("cancelled", "approved"),
        ):
            with self.subTest(current=current, target=target):
                with self.assertRaises(rules.TransferRuleError):
                    rules.validate_transition(current, target)

    def test_unknown_status_is_a_programming_error(self):
        with self.assertRaises(ValueError) as ctx:
            rules.validate_transition("bogus", "approved")
        self.assertNotIsInstance(ctx.exception, rules.TransferRuleError)