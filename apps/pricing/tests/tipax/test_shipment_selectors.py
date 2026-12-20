"""Tests for the Tipax shipment read helpers (no network)."""

from decimal import Decimal

from django.test import TestCase
from rest_framework.exceptions import NotFound

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.invoices.models import Invoice, InvoiceLine
from apps.invoices.rules import ISSUER_PLATFORM, KIND_ONLINE
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.pricing.models import TipaxShipment
from apps.pricing.shipping.tipax import shipment_selectors as selectors
from apps.pricing.shipping.tipax.shipment_rules import ShipmentRuleError

TEHRAN = "\u062a\u0647\u0631\u0627\u0646"


def make_invoice(buyer, warehouse):
    return Invoice.objects.create(
        kind=KIND_ONLINE,
        issuer_type=ISSUER_PLATFORM,
        store=None,
        warehouse=warehouse,
        created_by=buyer,
        number=1,
        issuer_name="Platform",
        buyer=buyer,
        buyer_name="Buyer",
        counterparty_name="Receiver",
        counterparty_phone="09121234567",
        delivery_province=TEHRAN,
        delivery_city=TEHRAN,
        delivery_address="Street 1",
    )


def add_line(invoice, store, warehouse, variant, position, total=100000):
    return InvoiceLine.objects.create(
        invoice=invoice,
        position=position,
        variant=variant,
        seller_store=store,
        warehouse=warehouse,
        product_name="Item %d" % position,
        quantity=Decimal("1"),
        unit_price=total,
        line_total=total,
    )


class ShipmentSelectorTestBase(TestCase):
    def setUp(self):
        super().setUp()
        self.buyer, self.store = make_store()
        self.warehouse = make_warehouse(
            store=self.store, name="WH", province=TEHRAN, city=TEHRAN
        )
        product = make_product(store=self.store)
        self.variant = make_variant(
            product,
            weight_grams=250,
            length_mm=100,
            width_mm=50,
            height_mm=10,
        )
        self.invoice = make_invoice(self.buyer, self.warehouse)


class LatestShipmentTests(ShipmentSelectorTestBase):
    def test_none_when_no_row(self):
        self.assertIsNone(
            selectors.latest_shipment(self.invoice, self.store)
        )

    def test_newest_row_is_returned(self):
        TipaxShipment.objects.create(
            invoice=self.invoice,
            store=self.store,
            status=TipaxShipment.Status.FAILED,
            secondary_trace_code="bk-1-%d-1" % self.store.pk,
            origin_latitude="35.7",
            origin_longitude="51.4",
        )
        newest = TipaxShipment.objects.create(
            invoice=self.invoice,
            store=self.store,
            status=TipaxShipment.Status.PENDING,
            secondary_trace_code="bk-1-%d-2" % self.store.pk,
            origin_latitude="35.7",
            origin_longitude="51.4",
        )
        self.assertEqual(
            selectors.latest_shipment(self.invoice, self.store).pk,
            newest.pk,
        )


class CollectParcelTests(ShipmentSelectorTestBase):
    def test_items_and_warehouse(self):
        line = add_line(
            self.invoice, self.store, self.warehouse, self.variant, 1
        )
        items, warehouse = selectors.collect_parcel(
            self.invoice, self.store
        )
        self.assertEqual(warehouse.pk, self.warehouse.pk)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["name"], line.product_name)
        self.assertEqual(items[0]["weight_grams"], 250)
        self.assertEqual(items[0]["length_mm"], 100)
        self.assertEqual(items[0]["width_mm"], 50)
        self.assertEqual(items[0]["height_mm"], 10)
        self.assertEqual(items[0]["quantity"], Decimal("1"))
        self.assertEqual(items[0]["line_total"], 100000)

    def test_no_line_of_store_is_404(self):
        _, other = make_store()
        with self.assertRaises(NotFound):
            selectors.collect_parcel(self.invoice, other)

    def test_line_without_warehouse_is_400(self):
        add_line(self.invoice, self.store, None, self.variant, 1)
        with self.assertRaises(ShipmentRuleError):
            selectors.collect_parcel(self.invoice, self.store)

    def test_manual_line_is_400(self):
        add_line(self.invoice, self.store, None, None, 1)
        with self.assertRaises(ShipmentRuleError):
            selectors.collect_parcel(self.invoice, self.store)

    def test_missing_weight_is_400(self):
        type(self.variant).objects.filter(pk=self.variant.pk).update(
            weight_grams=None
        )
        add_line(
            self.invoice, self.store, self.warehouse, self.variant, 1
        )
        with self.assertRaises(ShipmentRuleError):
            selectors.collect_parcel(self.invoice, self.store)

    def test_missing_length_is_400(self):
        type(self.variant).objects.filter(pk=self.variant.pk).update(
            length_mm=None
        )
        add_line(
            self.invoice, self.store, self.warehouse, self.variant, 1
        )
        with self.assertRaises(ShipmentRuleError):
            selectors.collect_parcel(self.invoice, self.store)

    def test_missing_height_is_allowed(self):
        type(self.variant).objects.filter(pk=self.variant.pk).update(
            height_mm=None
        )
        add_line(
            self.invoice, self.store, self.warehouse, self.variant, 1
        )
        items, _ = selectors.collect_parcel(self.invoice, self.store)
        self.assertIsNone(items[0]["height_mm"])

    def test_mixed_warehouses_is_400(self):
        second = make_warehouse(store=self.store, name="WH 2")
        add_line(
            self.invoice, self.store, self.warehouse, self.variant, 1
        )
        add_line(self.invoice, self.store, second, self.variant, 2)
        with self.assertRaises(ShipmentRuleError):
            selectors.collect_parcel(self.invoice, self.store)

    def test_warehouse_of_another_store_is_400(self):
        _, other = make_store()
        foreign = make_warehouse(store=other, name="Foreign")
        add_line(self.invoice, self.store, foreign, self.variant, 1)
        with self.assertRaises(ShipmentRuleError):
            selectors.collect_parcel(self.invoice, self.store)

    def test_central_warehouse_is_400(self):
        central = make_warehouse(store=None, name="Central")
        add_line(self.invoice, self.store, central, self.variant, 1)
        with self.assertRaises(ShipmentRuleError):
            selectors.collect_parcel(self.invoice, self.store)


class FindOriginWarehouseTests(ShipmentSelectorTestBase):
    def test_returns_warehouse_without_weight_check(self):
        type(self.variant).objects.filter(pk=self.variant.pk).update(
            weight_grams=None
        )
        add_line(
            self.invoice, self.store, self.warehouse, self.variant, 1
        )
        warehouse = selectors.find_origin_warehouse(
            self.invoice, self.store
        )
        self.assertEqual(warehouse.pk, self.warehouse.pk)

    def test_no_line_is_404(self):
        _, other = make_store()
        with self.assertRaises(NotFound):
            selectors.find_origin_warehouse(self.invoice, other)

    def test_line_without_warehouse_is_400(self):
        add_line(self.invoice, self.store, None, None, 1)
        with self.assertRaises(ShipmentRuleError):
            selectors.find_origin_warehouse(self.invoice, self.store)

    def test_mixed_warehouses_is_400(self):
        second = make_warehouse(store=self.store, name="WH 2")
        add_line(
            self.invoice, self.store, self.warehouse, self.variant, 1
        )
        add_line(self.invoice, self.store, second, self.variant, 2)
        with self.assertRaises(ShipmentRuleError):
            selectors.find_origin_warehouse(self.invoice, self.store)


class ItemTests(TestCase):
    def test_line_without_variant_is_400(self):
        line = InvoiceLine(product_name="Manual", quantity=Decimal("1"))
        with self.assertRaises(ShipmentRuleError):
            selectors._item(line)
