from django.test import SimpleTestCase

from apps.stores.print_settings import rules
from apps.stores.print_settings.serializers import (
    InvoiceSectionSerializer,
    PrintSettingsInputSerializer,
    ReceiptSectionSerializer,
)


class PrintSettingsSerializerTests(SimpleTestCase):
    def valid(self, data):
        serializer = PrintSettingsInputSerializer(data=data)
        self.assertTrue(serializer.is_valid(), serializer.errors)
        return serializer.validated_data

    def errors(self, data):
        serializer = PrintSettingsInputSerializer(data=data)
        self.assertFalse(serializer.is_valid())
        return serializer.errors

    def test_empty_body_is_valid(self):
        self.assertEqual(self.valid({}), {})

    def test_partial_section_keeps_only_sent_keys(self):
        data = self.valid({"invoice": {"title": "x"}})
        self.assertEqual(dict(data["invoice"]), {"title": "x"})
        self.assertNotIn("receipt", data)

    def test_unknown_top_level_key_is_rejected(self):
        self.assertIn("other", self.errors({"other": {}}))

    def test_unknown_key_inside_section_is_rejected(self):
        errors = self.errors({"invoice": {"nope": 1}})
        self.assertIn("nope", errors["invoice"])

    def test_receipt_has_no_line_color(self):
        errors = self.errors({"receipt": {"line_color": "#000000"}})
        self.assertIn("line_color", errors["receipt"])

    def test_invoice_has_no_cashier_name(self):
        errors = self.errors({"invoice": {"show_cashier_name": True}})
        self.assertIn("show_cashier_name", errors["invoice"])

    def test_invoice_paper_sizes(self):
        for size in rules.INVOICE_PAPER_SIZES:
            self.valid({"invoice": {"paper_size": size}})
        errors = self.errors({"invoice": {"paper_size": "80mm"}})
        self.assertIn("paper_size", errors["invoice"])

    def test_receipt_paper_sizes(self):
        for size in rules.RECEIPT_PAPER_SIZES:
            self.valid({"receipt": {"paper_size": size}})
        errors = self.errors({"receipt": {"paper_size": "a4"}})
        self.assertIn("paper_size", errors["receipt"])

    def test_line_color_must_be_hex(self):
        for color in ("#000000", "#1a2B3c"):
            self.valid({"invoice": {"line_color": color}})
        for bad in ("red", "#fff", "#12345g", "000000"):
            errors = self.errors({"invoice": {"line_color": bad}})
            self.assertIn("line_color", errors["invoice"])

    def test_title_length_and_blank(self):
        self.valid({"invoice": {"title": "ی" * 100}})
        for bad in ("ی" * 101, "", "   "):
            errors = self.errors({"invoice": {"title": bad}})
            self.assertIn("title", errors["invoice"])

    def test_footer_length_and_blank(self):
        self.valid({"invoice": {"footer_text": ""}})
        self.valid({"invoice": {"footer_text": "ی" * 500}})
        errors = self.errors({"invoice": {"footer_text": "ی" * 501}})
        self.assertIn("footer_text", errors["invoice"])

    def test_copies_rules(self):
        self.valid({"invoice": {"copies": ["seller"]}})
        self.valid({"invoice": {"copies": ["seller", "buyer"]}})
        for bad in ([], ["buyer", "buyer"], ["boss"]):
            errors = self.errors({"invoice": {"copies": bad}})
            self.assertIn("copies", errors["invoice"])

    def test_show_flags_must_be_booleans(self):
        self.valid({"invoice": {"show_logo": True, "show_tax": False}})
        for bad in ("maybe", None):
            errors = self.errors({"invoice": {"show_logo": bad}})
            self.assertIn("show_logo", errors["invoice"])

    def test_section_must_be_an_object(self):
        for bad in ([], "text", 5, None):
            self.assertIn("invoice", self.errors({"invoice": bad}))

    def test_body_must_be_an_object(self):
        serializer = PrintSettingsInputSerializer(data=[])
        self.assertFalse(serializer.is_valid())

    def test_field_names_match_default_config(self):
        defaults = rules.default_config()
        self.assertEqual(
            set(InvoiceSectionSerializer().fields), set(defaults["invoice"])
        )
        self.assertEqual(
            set(ReceiptSectionSerializer().fields), set(defaults["receipt"])
        )

    def test_validated_data_merges_into_full_config(self):
        data = self.valid({"receipt": {"paper_size": "58mm"}})
        merged = rules.merge_with_defaults(data)
        defaults = rules.default_config()
        self.assertEqual(merged["receipt"]["paper_size"], "58mm")
        self.assertEqual(merged["invoice"], defaults["invoice"])