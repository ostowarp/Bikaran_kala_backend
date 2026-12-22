"""Database rules of Invoice.shipping_total."""
from django.db import IntegrityError, transaction

from apps.invoices import rules
from apps.invoices.tests.test_models import InvoiceModelBase


class InvoiceShippingDbTests(InvoiceModelBase):
    def online(self, **extra):
        values = {
            "kind": rules.KIND_ONLINE,
            "issuer_type": rules.ISSUER_PLATFORM,
            "store": None,
            "warehouse": self.central,
            "buyer": self.user,
            "buyer_name": "Ali Rezaei",
            "counterparty_name": "Maryam",
            "counterparty_phone": "09121234567",
            "delivery_province": "Tehran",
            "delivery_city": "Tehran",
            "delivery_address": "Valiasr St",
        }
        values.update(extra)
        return values

    def assert_rejected(self, **extra):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.build(**extra)

    def test_default_is_zero(self):
        self.assertEqual(self.build().shipping_total, 0)

    def test_online_invoice_keeps_its_shipping(self):
        invoice = self.build(
            **self.online(shipping_total=50000, total=50990)
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.shipping_total, 50000)

    def test_total_must_include_the_shipping(self):
        self.assert_rejected(**self.online(shipping_total=50000))

    def test_shipping_cannot_be_negative(self):
        self.assert_rejected(**self.online(shipping_total=-100, total=890))

    def test_only_online_invoices_have_shipping(self):
        self.assert_rejected(shipping_total=500, total=1490)
# END_OF_FILE