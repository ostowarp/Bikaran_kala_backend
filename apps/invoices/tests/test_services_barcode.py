"""Tests that issue_invoice freezes the primary barcode on each line."""
from apps.catalog.factories import make_barcode
from apps.catalog.models import VariantBarcode
from apps.invoices.tests.issue_base import IssueBase


class IssueBarcodeTests(IssueBase):
    def link(self, variant, code=None, primary=True):
        barcode = make_barcode(variant.product, code=code)
        VariantBarcode.objects.create(
            variant=variant, barcode=barcode, is_primary=primary
        )
        return barcode

    def test_primary_barcode_is_copied(self):
        variant = self.make_item()
        barcode = self.link(variant)
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().barcode, barcode.code)

    def test_variant_without_barcode_gives_empty_text(self):
        variant = self.make_item()
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().barcode, "")

    def test_non_primary_barcode_is_not_copied(self):
        variant = self.make_item()
        self.link(variant, primary=False)
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().barcode, "")

    def test_primary_is_chosen_among_several(self):
        variant = self.make_item()
        self.link(variant, code="11111111", primary=False)
        main = self.link(variant, code="22222222", primary=True)
        self.link(variant, code="33333333", primary=False)
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().barcode, main.code)

    def test_longest_code_fits(self):
        variant = self.make_item()
        self.link(variant, code="12345678901234")
        invoice = self.issue([self.line(variant)])
        self.assertEqual(invoice.lines.get().barcode, "12345678901234")

    def test_each_line_gets_its_own_barcode(self):
        first = self.make_item()
        second = self.make_item()
        third = self.make_item()
        code_one = self.link(first, code="44444444").code
        code_two = self.link(second, code="55555555").code
        invoice = self.issue(
            [self.line(first), self.line(second), self.line(third)]
        )
        found = {
            line.variant_id: line.barcode for line in invoice.lines.all()
        }
        self.assertEqual(found[first.pk], code_one)
        self.assertEqual(found[second.pk], code_two)
        self.assertEqual(found[third.pk], "")

    def test_barcode_is_a_frozen_copy(self):
        variant = self.make_item()
        barcode = self.link(variant)
        invoice = self.issue([self.line(variant)])
        VariantBarcode.objects.filter(variant=variant).delete()
        self.assertEqual(invoice.lines.get().barcode, barcode.code)