from django.test import SimpleTestCase

from apps.stores.models import StorePrintSettings
from apps.stores.print_settings import rules
from apps.stores.print_settings.serializers import (
    InvoiceSectionSerializer,
    ReceiptSectionSerializer,
)
from apps.stores.tests.print_settings.test_print_settings_api import (
    PrintSettingsApiBase,
)

LINE_KEYS = ("show_line_image", "show_line_barcode", "show_line_sku")


class LineOptionDefaultsTests(SimpleTestCase):
    def test_invoice_defaults_are_off(self):
        invoice = rules.default_config()["invoice"]
        for key in LINE_KEYS:
            with self.subTest(key=key):
                self.assertIs(invoice[key], False)

    def test_receipt_has_no_line_options(self):
        receipt = rules.default_config()["receipt"]
        for key in LINE_KEYS:
            with self.subTest(key=key):
                self.assertNotIn(key, receipt)

    def test_merge_fills_missing_line_options(self):
        merged = rules.merge_with_defaults({"invoice": {"title": "x"}})
        for key in LINE_KEYS:
            with self.subTest(key=key):
                self.assertIs(merged["invoice"][key], False)


class LineOptionSerializerTests(SimpleTestCase):
    def test_invoice_accepts_booleans(self):
        for key in LINE_KEYS:
            for value in (True, False):
                with self.subTest(key=key, value=value):
                    serializer = InvoiceSectionSerializer(data={key: value})
                    self.assertTrue(serializer.is_valid(), serializer.errors)
                    self.assertIs(serializer.validated_data[key], value)

    def test_invoice_rejects_non_booleans(self):
        for key in LINE_KEYS:
            for value in ("maybe", None):
                with self.subTest(key=key, value=value):
                    serializer = InvoiceSectionSerializer(data={key: value})
                    self.assertFalse(serializer.is_valid())
                    self.assertIn(key, serializer.errors)

    def test_receipt_rejects_line_options(self):
        for key in LINE_KEYS:
            with self.subTest(key=key):
                serializer = ReceiptSectionSerializer(data={key: True})
                self.assertFalse(serializer.is_valid())
                self.assertIn(key, serializer.errors)


class LineOptionApiTests(PrintSettingsApiBase):
    def flags(self, response):
        invoice = response.data["invoice"]
        return {key: invoice[key] for key in LINE_KEYS}

    def test_get_without_saved_row_is_off(self):
        self.login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        off = dict.fromkeys(LINE_KEYS, False)
        self.assertEqual(self.flags(response), off)

    def test_put_turns_only_the_sent_key_on(self):
        self.login(self.owner)
        response = self.put({"invoice": {"show_line_image": True}})
        self.assertEqual(response.status_code, 200)
        expected = dict.fromkeys(LINE_KEYS, False)
        expected["show_line_image"] = True
        self.assertEqual(self.flags(response), expected)
        again = self.client.get(self.url)
        self.assertEqual(self.flags(again), expected)
        for key in LINE_KEYS:
            with self.subTest(key=key):
                self.assertNotIn(key, again.data["receipt"])

    def test_put_without_keys_turns_them_off(self):
        self.login(self.owner)
        on = {key: True for key in LINE_KEYS}
        self.assertEqual(self.put({"invoice": on}).status_code, 200)
        response = self.put({"invoice": {"title": "x"}})
        self.assertEqual(response.status_code, 200)
        off = dict.fromkeys(LINE_KEYS, False)
        self.assertEqual(self.flags(response), off)

    def test_receipt_rejects_line_options(self):
        self.login(self.owner)
        for key in LINE_KEYS:
            with self.subTest(key=key):
                response = self.put({"receipt": {key: True}})
                self.assertEqual(response.status_code, 400)
                self.assertIn(key, self.details(response)["receipt"])

    def test_non_boolean_value_is_rejected(self):
        self.login(self.owner)
        for key in LINE_KEYS:
            with self.subTest(key=key):
                response = self.put({"invoice": {key: "maybe"}})
                self.assertEqual(response.status_code, 400)
                self.assertIn(key, self.details(response)["invoice"])

    def test_old_saved_row_without_keys_gets_off(self):
        StorePrintSettings.objects.create(
            store=self.store, config={"invoice": {"title": "x"}}
        )
        self.login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        off = dict.fromkeys(LINE_KEYS, False)
        self.assertEqual(self.flags(response), off)