"""Tests of issue_invoice: errors found in the lines."""
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import ProductVariant
from apps.invoices import rules
from apps.invoices.models import Invoice, InvoiceCounter, InvoiceLine
from apps.invoices.tests.test_services_header import HeaderBase

ROW = "\u0631\u062f\u06cc\u0641"


class LineErrorTests(HeaderBase):
    def rejected(self, lines):
        """Issue with these lines; return the messages under `lines`."""
        with self.assertRaises(ValidationError) as ctx:
            self.issue(lines)
        self.assertEqual(list(ctx.exception.detail), ["lines"])
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceLine.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)
        return [str(text) for text in ctx.exception.detail["lines"]]

    def assert_rows(self, messages, numbers):
        """Messages start with the row word and a number, in this order."""
        heads = [text.split(":")[0] for text in messages]
        self.assertEqual(heads, [f"{ROW} {n}" for n in numbers])

    def loose_variant(self):
        """A variant that this store does not sell."""
        product = make_product(created_by=self.actor, store=self.store)
        return make_variant(product)

    def test_empty_or_wrong_type_is_rejected(self):
        for lines in ([], (), None, "abc"):
            with self.subTest(lines=lines):
                self.assertEqual(len(self.rejected(lines)), 1)

    def test_too_many_lines_is_rejected(self):
        count = rules.MAX_LINES_PER_INVOICE + 1
        lines = [self.line(self.variant)] * count
        self.assertEqual(len(self.rejected(lines)), 1)

    def test_line_must_be_a_dict(self):
        self.assert_rows(self.rejected(["text"]), [1])

    def test_unknown_key_is_rejected(self):
        good = self.line(self.variant)
        bad = self.line(self.variant, color="red")
        self.assert_rows(self.rejected([good, bad]), [2])

    def test_missing_fields_are_rejected(self):
        for key in ("quantity", "unit_price"):
            with self.subTest(key=key):
                bad = self.line(self.variant)
                del bad[key]
                self.assert_rows(self.rejected([bad]), [1])

    def test_variant_must_be_a_saved_object(self):
        for variant in (None, ProductVariant()):
            with self.subTest(variant=variant):
                bad = self.line(variant)
                self.assert_rows(self.rejected([bad]), [1])

    def test_seller_store_is_only_for_online(self):
        bad = self.line(self.variant, seller_store=self.store)
        self.assert_rows(self.rejected([bad]), [1])

    def test_quantity_must_be_positive(self):
        for quantity in (0, -1):
            with self.subTest(quantity=quantity):
                bad = self.line(self.variant, quantity)
                self.assert_rows(self.rejected([bad]), [1])

    def test_item_without_a_store_product_is_rejected(self):
        bad = self.line(self.loose_variant())
        self.assert_rows(self.rejected([bad]), [1])

    def test_item_of_another_store_is_rejected(self):
        _owner, other = make_store()
        foreign = self.make_item(store=other)
        self.assert_rows(self.rejected([self.line(foreign)]), [1])

    def test_inactive_store_product_is_rejected(self):
        inactive = self.make_item(is_active=False)
        self.assert_rows(self.rejected([self.line(inactive)]), [1])

    def test_all_errors_come_together(self):
        inactive = self.make_item(is_active=False)
        lines = [
            "text",
            self.line(self.variant),
            self.line(self.loose_variant()),
            self.line(inactive),
        ]
        self.assert_rows(self.rejected(lines), [1, 3, 4])

    def test_a_bad_third_line_leaves_nothing(self):
        good = self.line(self.variant)
        bad = self.line(self.variant, 0)
        self.assert_rows(self.rejected([good, good, bad]), [3])