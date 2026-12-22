"""Tests of the shipping fee of an online invoice."""
from unittest.mock import patch

from apps.access.factories import make_store
from apps.invoices.models import Invoice, InvoiceCounter
from apps.invoices.tests.test_services_online import OnlineBase
from apps.pricing.exceptions import ShippingRouteNotPricedError
from apps.pricing.models import PlatformShippingSettings


def set_shipping(default=None, threshold=None):
    return PlatformShippingSettings.objects.create(
        id=1,
        default_amount_rial=default,
        free_threshold_rial=threshold,
    )


class ShippingBase(OnlineBase):
    def charge(self, lines=None, **extra):
        return self.issue_online(lines, charge_shipping=True, **extra)

    def two_stores(self):
        """The item of a second seller and that seller store."""
        _owner, other = make_store()
        return self.make_item(store=other), other


class ShippingFeeTests(ShippingBase):
    def test_no_charge_means_zero_even_with_settings(self):
        set_shipping(default=40000)
        invoice = self.issue_online()
        self.assertEqual(invoice.shipping_total, 0)
        self.assertEqual(invoice.total, 100000)

    def test_default_fee_is_added_to_the_total(self):
        set_shipping(default=40000, threshold=200000)
        invoice = self.charge()
        invoice.refresh_from_db()
        self.assertEqual(invoice.shipping_total, 40000)
        self.assertEqual(invoice.subtotal, 100000)
        self.assertEqual(invoice.tax_total, 0)
        self.assertEqual(invoice.total, 140000)

    def test_value_at_the_threshold_is_free(self):
        set_shipping(default=40000, threshold=100000)
        invoice = self.charge()
        self.assertEqual(invoice.shipping_total, 0)
        self.assertEqual(invoice.total, 100000)

    def test_value_below_the_threshold_pays(self):
        set_shipping(default=40000, threshold=100001)
        self.assertEqual(self.charge().shipping_total, 40000)

    def test_free_threshold_needs_no_default(self):
        set_shipping(threshold=100000)
        self.assertEqual(self.charge().shipping_total, 0)

    def test_shipping_has_no_tax(self):
        set_shipping(default=40000)
        tax_class = self.tax_class("9", online="20")
        variant = self.make_item(tax_class=tax_class)
        invoice = self.charge([self.online_line(variant)])
        self.assertEqual(invoice.tax_total, 20000)
        self.assertEqual(invoice.subtotal, 100000)
        self.assertEqual(invoice.total, 160000)


class ShippingPackageTests(ShippingBase):
    def test_each_seller_is_one_package(self):
        second, other = self.two_stores()
        set_shipping(default=40000, threshold=200000)
        invoice = self.charge(
            [
                self.online_line(unit_price=300000),
                self.online_line(second, other, 50000),
            ]
        )
        self.assertEqual(invoice.shipping_total, 40000)
        self.assertEqual(invoice.total, 390000)

    def test_two_paid_packages_add_up(self):
        second, other = self.two_stores()
        set_shipping(default=40000, threshold=200000)
        invoice = self.charge(
            [self.online_line(), self.online_line(second, other)]
        )
        self.assertEqual(invoice.shipping_total, 80000)
        self.assertEqual(invoice.total, 280000)

    def test_lines_of_one_seller_share_one_package(self):
        second = self.make_item()
        set_shipping(default=40000, threshold=200000)
        invoice = self.charge(
            [
                self.online_line(unit_price=150000),
                self.online_line(second, unit_price=150000),
            ]
        )
        self.assertEqual(invoice.shipping_total, 0)
        self.assertEqual(invoice.total, 300000)


class ShippingRejectTests(ShippingBase):
    def assert_nothing_left(self):
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)

    def test_missing_settings_reject_the_invoice(self):
        with self.assertRaises(ShippingRouteNotPricedError):
            self.charge()
        self.assert_nothing_left()

    def test_missing_default_below_threshold_rejects(self):
        set_shipping(threshold=200000)
        with self.assertRaises(ShippingRouteNotPricedError):
            self.charge()
        self.assert_nothing_left()

    def test_charge_is_only_for_online_invoices(self):
        set_shipping(default=40000)
        with self.assertRaises(ValueError):
            self.issue_one(charge_shipping=True)
        self.assert_nothing_left()

    def test_audit_event_has_the_shipping_total(self):
        set_shipping(default=40000)
        with patch("apps.invoices.services.log_event") as logged:
            self.charge()
        logged.assert_called_once()
        meta = logged.call_args.kwargs["metadata"]
        self.assertEqual(meta["shipping_total"], 40000)
        self.assertEqual(meta["total"], 140000)
# END_OF_FILE