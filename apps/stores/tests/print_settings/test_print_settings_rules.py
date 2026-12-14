import re

from django.test import SimpleTestCase

from apps.stores.print_settings import rules

SHARED_SHOW_KEYS = {
    "show_logo",
    "show_stamp",
    "show_store_name",
    "show_seller_name",
    "show_economic_code",
    "show_postal_code",
    "show_phone",
    "show_address",
    "show_qr_code",
    "show_barcode",
    "show_buyer_info",
    "show_tax",
    "show_order_note",
}
INVOICE_KEYS = SHARED_SHOW_KEYS | {
    "title",
    "paper_size",
    "line_color",
    "show_line_image",
    "show_line_barcode",
    "show_line_sku",
    "copies",
    "footer_text",
}
RECEIPT_KEYS = SHARED_SHOW_KEYS | {
    "title",
    "paper_size",
    "copies",
    "footer_text",
    "show_cashier_name",
}


class DefaultConfigTests(SimpleTestCase):
    def test_has_invoice_and_receipt_sections(self):
        self.assertEqual(set(rules.default_config()), {"invoice", "receipt"})

    def test_invoice_has_expected_keys(self):
        self.assertEqual(set(rules.default_config()["invoice"]), INVOICE_KEYS)

    def test_receipt_has_expected_keys(self):
        self.assertEqual(set(rules.default_config()["receipt"]), RECEIPT_KEYS)

    def test_default_paper_sizes_are_allowed(self):
        config = rules.default_config()
        self.assertIn(config["invoice"]["paper_size"], rules.INVOICE_PAPER_SIZES)
        self.assertIn(config["receipt"]["paper_size"], rules.RECEIPT_PAPER_SIZES)

    def test_default_line_color_is_valid_hex(self):
        color = rules.default_config()["invoice"]["line_color"]
        self.assertIsNotNone(re.match(rules.HEX_COLOR_REGEX, color))

    def test_default_copies_are_valid(self):
        config = rules.default_config()
        for section in ("invoice", "receipt"):
            copies = config[section]["copies"]
            self.assertTrue(copies, section)
            self.assertEqual(len(copies), len(set(copies)), section)
            self.assertTrue(set(copies) <= set(rules.COPY_CHOICES), section)

    def test_default_config_returns_independent_copy(self):
        first = rules.default_config()
        first["invoice"]["copies"].append("seller")
        first["invoice"]["title"] = "x"
        second = rules.default_config()
        self.assertEqual(second["invoice"]["copies"], ["buyer"])
        self.assertNotEqual(second["invoice"]["title"], "x")

    def test_all_show_options_default_to_booleans(self):
        config = rules.default_config()
        for section, values in config.items():
            for key, value in values.items():
                if key.startswith("show_"):
                    self.assertIsInstance(value, bool, f"{section}.{key}")

    def test_default_texts_are_within_limits(self):
        config = rules.default_config()
        for section in ("invoice", "receipt"):
            self.assertLessEqual(
                len(config[section]["title"]), rules.TITLE_MAX_LENGTH
            )
            self.assertLessEqual(
                len(config[section]["footer_text"]), rules.FOOTER_MAX_LENGTH
            )


class MergeWithDefaultsTests(SimpleTestCase):
    def test_empty_data_gives_defaults(self):
        self.assertEqual(rules.merge_with_defaults({}), rules.default_config())

    def test_override_keeps_other_keys_default(self):
        merged = rules.merge_with_defaults(
            {"invoice": {"title": "فاکتور من", "show_logo": False}}
        )
        defaults = rules.default_config()
        self.assertEqual(merged["invoice"]["title"], "فاکتور من")
        self.assertIs(merged["invoice"]["show_logo"], False)
        self.assertEqual(
            merged["invoice"]["paper_size"], defaults["invoice"]["paper_size"]
        )

    def test_missing_section_is_default(self):
        merged = rules.merge_with_defaults({"invoice": {"title": "x"}})
        self.assertEqual(merged["receipt"], rules.default_config()["receipt"])

    def test_does_not_change_or_share_input(self):
        data = {"invoice": {"copies": ["seller", "buyer"]}}
        merged = rules.merge_with_defaults(data)
        merged["invoice"]["copies"].append("x")
        self.assertEqual(data, {"invoice": {"copies": ["seller", "buyer"]}})


class ConfigSizeTests(SimpleTestCase):
    def test_size_counts_utf8_bytes(self):
        self.assertEqual(rules.config_size_bytes({"a": "ی"}), 11)

    def test_default_config_is_small(self):
        size = rules.config_size_bytes(rules.default_config())
        self.assertLess(size, rules.MAX_CONFIG_BYTES)

    def test_worst_case_texts_fit_under_limit(self):
        config = rules.default_config()
        for section in config:
            config[section]["title"] = "ی" * rules.TITLE_MAX_LENGTH
            config[section]["footer_text"] = "ی" * rules.FOOTER_MAX_LENGTH
        size = rules.config_size_bytes(config)
        self.assertGreater(size, 2400)
        self.assertLess(size, rules.MAX_CONFIG_BYTES)