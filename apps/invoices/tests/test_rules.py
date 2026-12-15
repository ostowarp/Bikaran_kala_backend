"""Tests for invoice domain rules and calculations."""
import unittest
from decimal import Decimal

from apps.invoices import rules


class TestCalculateLineAmounts(unittest.TestCase):
    def test_simple_line_without_tax_and_discount(self):
        res = rules.calculate_line_amounts(
            quantity=2,
            unit_price=500_000,
        )
        self.assertEqual(res["base_amount"], Decimal("1000000"))
        self.assertEqual(res["discount_amount"], Decimal("0"))
        self.assertEqual(res["net_amount"], Decimal("1000000"))
        self.assertEqual(res["tax_percent"], Decimal("0.00"))
        self.assertEqual(res["tax_amount"], Decimal("0"))
        self.assertEqual(res["line_total"], Decimal("1000000"))

    def test_line_with_discount_and_tax_excluded(self):
        res = rules.calculate_line_amounts(
            quantity="3",
            unit_price=100_000,
            discount_amount=30_000,
            tax_percent="10.0",
            prices_include_tax=False,
        )
        self.assertEqual(res["base_amount"], Decimal("300000"))
        self.assertEqual(res["discount_amount"], Decimal("30000"))
        self.assertEqual(res["net_amount"], Decimal("270000"))
        self.assertEqual(res["tax_percent"], Decimal("10.00"))
        self.assertEqual(res["tax_amount"], Decimal("27000"))
        self.assertEqual(res["line_total"], Decimal("297000"))

    def test_line_with_tax_included(self):
        res = rules.calculate_line_amounts(
            quantity=1,
            unit_price=110_000,
            discount_amount=0,
            tax_percent=10,
            prices_include_tax=True,
        )
        self.assertEqual(res["base_amount"], Decimal("110000"))
        self.assertEqual(res["line_total"], Decimal("110000"))
        self.assertEqual(res["tax_amount"], Decimal("10000"))
        self.assertEqual(res["net_amount"], Decimal("100000"))

    def test_rounding_half_up(self):
        res = rules.calculate_line_amounts(
            quantity=Decimal("1.5"),
            unit_price=333_333,
            allows_decimal=True,
        )
        self.assertEqual(res["base_amount"], Decimal("500000"))

        res_tax = rules.calculate_line_amounts(
            quantity=1,
            unit_price=15,
            tax_percent=10,
            prices_include_tax=False,
        )
        self.assertEqual(res_tax["tax_amount"], Decimal("2"))

    def test_decimal_quantity_rejected_when_not_allowed(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.calculate_line_amounts(
                quantity="1.5",
                unit_price=10_000,
                allows_decimal=False,
            )

    def test_discount_greater_than_base_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.calculate_line_amounts(
                quantity=1,
                unit_price=100_000,
                discount_amount=100_001,
            )

    def test_invalid_numbers_raise(self):
        for bad_qty in (0, -1, "abc", True, None, "1_000"):
            with self.subTest(qty=bad_qty):
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.clean_quantity(bad_qty)

        for bad_price in (-1, "xyz", True, "1.5", "10_000"):
            with self.subTest(price=bad_price):
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.clean_unit_price(bad_price)

        for bad_tax in (-1, 101, "bad", True, "10.123"):
            with self.subTest(tax=bad_tax):
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.clean_tax_percent(bad_tax)


class TestInvoiceHeaderValidation(unittest.TestCase):
    def test_online_invoice_valid(self):
        rules.validate_invoice_header(
            kind=rules.KIND_ONLINE,
            issuer_type=rules.ISSUER_PLATFORM,
            store_id=None,
            warehouse_store_id=1,
            party_id=None,
            buyer_id=42,
            buyer_name="Ali Rezaei",
        )

    def test_online_without_buyer_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_invoice_header(
                kind=rules.KIND_ONLINE,
                issuer_type=rules.ISSUER_PLATFORM,
                store_id=None,
                warehouse_store_id=1,
                buyer_name="Ali Rezaei",
            )

    def test_online_without_buyer_name_is_valid(self):
        for name in (None, "", "   "):
            with self.subTest(name=name):
                rules.validate_invoice_header(
                    kind=rules.KIND_ONLINE,
                    issuer_type=rules.ISSUER_PLATFORM,
                    store_id=None,
                    warehouse_store_id=1,
                    buyer_id=42,
                    buyer_name=name,
                )

    def test_store_invoice_with_buyer_name_raises(self):
        kinds = (
            rules.KIND_PURCHASE,
            rules.KIND_SALE,
            rules.KIND_POS,
        )
        for kind in kinds:
            with self.subTest(kind=kind):
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.validate_invoice_header(
                        kind=kind,
                        issuer_type=rules.ISSUER_STORE,
                        store_id=5,
                        warehouse_store_id=5,
                        buyer_name="Ali",
                    )

    def test_store_invoice_with_online_only_fields_raises(self):
        for field in (
            "buyer_phone",
            "shipping_method",
            "payment_method",
        ):
            with self.subTest(field=field):
                with self.assertRaises(rules.InvoiceRuleError):
                    rules.validate_invoice_header(
                        kind=rules.KIND_SALE,
                        issuer_type=rules.ISSUER_STORE,
                        store_id=5,
                        warehouse_store_id=5,
                        **{field: "x"},
                    )

    def test_pos_with_party_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_invoice_header(
                kind=rules.KIND_POS,
                issuer_type=rules.ISSUER_STORE,
                store_id=5,
                warehouse_store_id=5,
                party_id=10,
            )

    def test_online_invoice_with_store_issuer_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_invoice_header(
                kind=rules.KIND_ONLINE,
                issuer_type=rules.ISSUER_STORE,
                store_id=1,
                warehouse_store_id=1,
            )

    def test_online_invoice_with_party_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_invoice_header(
                kind=rules.KIND_ONLINE,
                issuer_type=rules.ISSUER_PLATFORM,
                store_id=None,
                warehouse_store_id=None,
                party_id=99,
            )

    def test_store_invoice_valid(self):
        rules.validate_invoice_header(
            kind=rules.KIND_SALE,
            issuer_type=rules.ISSUER_STORE,
            store_id=5,
            warehouse_store_id=5,
            party_id=10,
        )

    def test_store_invoice_with_platform_issuer_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_invoice_header(
                kind=rules.KIND_SALE,
                issuer_type=rules.ISSUER_PLATFORM,
                store_id=5,
                warehouse_store_id=5,
            )

    def test_purchase_allowed_in_central_warehouse(self):
        rules.validate_invoice_header(
            kind=rules.KIND_PURCHASE,
            issuer_type=rules.ISSUER_STORE,
            store_id=7,
            warehouse_store_id=None,
        )

    def test_purchase_in_other_seller_warehouse_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_invoice_header(
                kind=rules.KIND_PURCHASE,
                issuer_type=rules.ISSUER_STORE,
                store_id=7,
                warehouse_store_id=8,
            )

    def test_sale_in_central_warehouse_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_line_warehouse(
                kind=rules.KIND_SALE,
                store_id=7,
                warehouse_id=1,
                warehouse_store_id=None,
                warehouse_is_active=True,
            )


class TestPlatformPrintConfig(unittest.TestCase):
    def test_default_config_is_valid(self):
        cfg = rules.default_platform_config()
        validated = rules.validate_platform_print_config(cfg)
        self.assertEqual(validated["invoice"]["paper_size"], "a4")
        self.assertTrue(validated["invoice"]["show_seller_store_column"])

    def test_merge_preserves_unspecified_defaults(self):
        merged = rules.merge_platform_defaults(
            {"invoice": {"title": "فاکتور ویژه"}}
        )
        self.assertEqual(merged["invoice"]["title"], "فاکتور ویژه")
        self.assertEqual(merged["invoice"]["paper_size"], "a4")
        self.assertTrue(merged["invoice"]["show_logo"])

    def test_invalid_color_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_platform_print_config(
                {"invoice": {"line_color": "red"}}
            )

    def test_invalid_paper_size_raises(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_platform_print_config(
                {"invoice": {"paper_size": "b5"}}
            )

    def test_boolean_fields_must_be_bool(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.validate_platform_print_config(
                {"invoice": {"show_logo": "yes"}}
            )


class TestCleanText(unittest.TestCase):
    def test_clean_text_trim_and_spaces(self):
        cleaned = rules.clean_text(
            "  سلام    دنیا  ", label="متن", max_length=50
        )
        self.assertEqual(cleaned, "سلام دنیا")

    def test_clean_text_required(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_text("", label="عنوان", max_length=50, required=True)

    def test_clean_text_length_limit(self):
        with self.assertRaises(rules.InvoiceRuleError):
            rules.clean_text("abc", label="کد", max_length=2)