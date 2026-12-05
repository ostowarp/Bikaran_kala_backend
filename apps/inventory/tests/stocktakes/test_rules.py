from decimal import Decimal

from django.test import SimpleTestCase

from apps.inventory.stocktakes import rules
from apps.inventory.stocktakes.rules import StocktakeRuleError

STATUSES = ["counting", "submitted", "applied", "rejected", "cancelled"]


class NoteTests(SimpleTestCase):
    def test_note_is_trimmed_and_collapsed(self):
        self.assertEqual(rules.clean_note("  a   b \n c "), "a b c")

    def test_note_too_long_is_rejected(self):
        with self.assertRaises(StocktakeRuleError):
            rules.clean_note("x" * 201)

    def test_rejection_reason_needs_five_chars(self):
        with self.assertRaises(StocktakeRuleError):
            rules.clean_rejection_reason("abcd")

    def test_rejection_reason_of_five_chars_is_ok(self):
        self.assertEqual(rules.clean_rejection_reason(" abcde "), "abcde")

    def test_line_note_is_optional_without_discrepancy(self):
        self.assertEqual(rules.clean_line_note("", has_discrepancy=False), "")

    def test_line_note_is_required_with_discrepancy(self):
        for value in ["", "abcd", "     "]:
            with self.subTest(value=value):
                with self.assertRaises(StocktakeRuleError):
                    rules.clean_line_note(value, has_discrepancy=True)


class QuantityTests(SimpleTestCase):
    def clean(self, value, allows_decimal=False):
        return rules.clean_counted_quantity(value, allows_decimal=allows_decimal)

    def test_zero_is_a_real_count(self):
        self.assertEqual(self.clean("0"), Decimal("0"))

    def test_negative_is_rejected(self):
        with self.assertRaises(StocktakeRuleError):
            self.clean("-1")

    def test_missing_or_bad_value_is_rejected(self):
        for value in [None, "", "abc", True, "1_0"]:
            with self.subTest(value=value):
                with self.assertRaises(StocktakeRuleError):
                    self.clean(value)

    def test_fraction_needs_a_decimal_unit(self):
        with self.assertRaises(StocktakeRuleError):
            self.clean("1.5")
        self.assertEqual(self.clean("1.5", True), Decimal("1.500"))

    def test_more_than_three_decimals_is_rejected(self):
        with self.assertRaises(StocktakeRuleError):
            self.clean("1.0001", True)

    def test_result_has_three_places(self):
        self.assertEqual(str(self.clean("8")), "8.000")


class DiscrepancyTests(SimpleTestCase):
    def test_uncounted_is_not_a_discrepancy(self):
        self.assertFalse(rules.has_discrepancy(Decimal("10"), None))

    def test_equal_is_not_a_discrepancy(self):
        self.assertFalse(rules.has_discrepancy(Decimal("10"), Decimal("10.000")))

    def test_different_is_a_discrepancy(self):
        self.assertTrue(rules.has_discrepancy(Decimal("10"), Decimal("8")))
        self.assertTrue(rules.has_discrepancy(Decimal("5"), Decimal("0")))


class TransitionTests(SimpleTestCase):
    def test_allowed_transitions(self):
        allowed = [
            ("counting", "submitted"),
            ("counting", "cancelled"),
            ("submitted", "applied"),
            ("submitted", "rejected"),
            ("submitted", "cancelled"),
        ]
        for current, target in allowed:
            with self.subTest(current=current, target=target):
                rules.validate_transition(current, target)

    def test_forbidden_transitions(self):
        forbidden = [
            ("counting", "applied"),
            ("counting", "rejected"),
            ("submitted", "counting"),
            ("applied", "cancelled"),
            ("rejected", "counting"),
            ("cancelled", "counting"),
        ]
        for current, target in forbidden:
            with self.subTest(current=current, target=target):
                with self.assertRaises(StocktakeRuleError):
                    rules.validate_transition(current, target)

    def test_final_statuses_have_no_exit(self):
        for current in ["applied", "rejected", "cancelled"]:
            for target in STATUSES:
                with self.subTest(current=current, target=target):
                    with self.assertRaises(StocktakeRuleError):
                        rules.validate_transition(current, target)

    def test_unknown_status_is_a_programming_error(self):
        with self.assertRaises(ValueError) as caught:
            rules.validate_transition("unknown", "applied")
        self.assertNotIsInstance(caught.exception, StocktakeRuleError)

    def test_only_counting_is_editable(self):
        rules.validate_editable("counting")
        for status in STATUSES[1:]:
            with self.subTest(status=status):
                with self.assertRaises(StocktakeRuleError):
                    rules.validate_editable(status)


class LineRulesTests(SimpleTestCase):
    def test_empty_count_is_rejected(self):
        for kind in ["full", "partial"]:
            with self.subTest(kind=kind):
                with self.assertRaises(StocktakeRuleError):
                    rules.validate_line_count(kind, 0)

    def test_partial_has_an_upper_limit(self):
        rules.validate_line_count("partial", rules.MAX_PARTIAL_LINES)
        with self.assertRaises(StocktakeRuleError):
            rules.validate_line_count("partial", rules.MAX_PARTIAL_LINES + 1)

    def test_full_has_no_upper_limit(self):
        rules.validate_line_count("full", rules.MAX_PARTIAL_LINES + 1)

    def test_unknown_kind_is_a_programming_error(self):
        with self.assertRaises(ValueError) as caught:
            rules.validate_line_count("other", 1)
        self.assertNotIsInstance(caught.exception, StocktakeRuleError)

    def test_duplicate_lines_are_rejected(self):
        with self.assertRaises(StocktakeRuleError):
            rules.validate_unique_lines([(1, 5), (2, 5), (1, 5)])
        with self.assertRaises(StocktakeRuleError):
            rules.validate_unique_lines([(1, None), (1, None)])

    def test_same_variant_with_another_owner_is_allowed(self):
        rules.validate_unique_lines([(1, 5), (1, 6), (1, None)])

    def test_all_lines_must_be_counted(self):
        rules.validate_ready_to_submit(0)
        with self.assertRaises(StocktakeRuleError):
            rules.validate_ready_to_submit(2)


class StaleTests(SimpleTestCase):
    def stale(self, **changes):
        values = {
            "expected_quantity": Decimal("10"),
            "expected_last_movement_id": 7,
            "current_quantity": Decimal("10"),
            "current_last_movement_id": 7,
        }
        values.update(changes)
        return rules.is_stale(**values)

    def test_unchanged_stock_is_not_stale(self):
        self.assertFalse(self.stale())

    def test_changed_quantity_is_stale(self):
        self.assertTrue(self.stale(current_quantity=Decimal("9")))

    def test_same_quantity_after_new_movements_is_stale(self):
        self.assertTrue(self.stale(current_last_movement_id=9))

    def test_row_created_after_the_start_is_stale(self):
        self.assertTrue(
            self.stale(
                expected_quantity=Decimal("0"),
                expected_last_movement_id=None,
                current_quantity=Decimal("0"),
                current_last_movement_id=3,
            )
        )