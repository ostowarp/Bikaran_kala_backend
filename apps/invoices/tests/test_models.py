"""Database rules of the invoice models."""

from decimal import Decimal

from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store, make_user
from apps.catalog.factories import make_product, make_variant
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules
from apps.invoices.models import (
    Invoice,
    InvoiceCounter,
    InvoiceLine,
    PlatformProfile,
)
from apps.parties.tests.base import make_party


class InvoiceModelBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        _, cls.store = make_store()
        _, cls.other_store = make_store()
        cls.warehouse = make_warehouse(cls.store)
        cls.central = make_warehouse(None, name="Central")
        cls.user = make_user()

    @classmethod
    def build(cls, **extra):
        values = {
            "kind": rules.KIND_SALE,
            "issuer_type": rules.ISSUER_STORE,
            "store": cls.store,
            "warehouse": cls.warehouse,
            "created_by": cls.user,
            "number": 1,
            "issuer_name": "Shop",
            "subtotal": 1000,
            "discount_total": 100,
            "tax_total": 90,
            "total": 990,
        }
        values.update(extra)
        return Invoice.objects.create(**values)


class InvoiceModelTests(InvoiceModelBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.party = make_party(cls.store)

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

    def test_choices_match_rules(self):
        self.assertEqual(tuple(Invoice.Kind.values), rules.ALL_KINDS)
        self.assertEqual(
            tuple(Invoice.IssuerType.values), rules.ALL_ISSUERS
        )
        self.assertEqual(
            tuple(Invoice.Status.values), rules.ALL_STATUSES
        )

    def test_defaults(self):
        invoice = self.build()
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, rules.STATUS_ISSUED)
        self.assertIsNotNone(invoice.issued_at)
        self.assertIsNotNone(invoice.created_at)
        self.assertIsNone(invoice.party)
        self.assertIsNone(invoice.buyer)
        for field in (
            "issuer_address",
            "issuer_phone",
            "issuer_postal_code",
            "counterparty_name",
            "counterparty_phone",
            "buyer_name",
            "buyer_phone",
            "shipping_method",
            "payment_method",
            "delivery_province",
            "delivery_city",
            "delivery_address",
            "delivery_postal_code",
            "note",
        ):
            self.assertEqual(getattr(invoice, field), "", field)

    def test_online_invoice_is_valid(self):
        invoice = self.build(**self.online())
        invoice.refresh_from_db()
        self.assertIsNone(invoice.store)
        self.assertEqual(invoice.buyer, self.user)
        self.assertEqual(invoice.issuer_type, rules.ISSUER_PLATFORM)

    def test_online_with_store_rejected(self):
        self.assert_rejected(**self.online(store=self.store))

    def test_online_with_store_issuer_rejected(self):
        self.assert_rejected(
            **self.online(issuer_type=rules.ISSUER_STORE)
        )

    def test_store_kind_without_store_rejected(self):
        self.assert_rejected(store=None)

    def test_platform_issuer_on_store_kind_rejected(self):
        self.assert_rejected(issuer_type=rules.ISSUER_PLATFORM)

    def test_party_allowed_on_purchase_and_sale(self):
        self.build(kind=rules.KIND_PURCHASE, party=self.party)
        self.build(kind=rules.KIND_SALE, party=self.party)
        self.assertEqual(
            Invoice.objects.filter(party=self.party).count(), 2
        )

    def test_party_rejected_on_pos_and_online(self):
        self.assert_rejected(kind=rules.KIND_POS, party=self.party)
        self.assert_rejected(**self.online(party=self.party))

    def test_buyer_rejected_on_store_kind(self):
        self.assert_rejected(buyer=self.user)

    def test_online_without_buyer_rejected(self):
        self.assert_rejected(**self.online(buyer=None))

    def test_online_without_buyer_name_allowed(self):
        invoice = self.build(**self.online(buyer_name=""))
        self.assertEqual(invoice.buyer_name, "")

    def test_online_requires_receiver_fields(self):
        for field in (
            "counterparty_name",
            "counterparty_phone",
            "delivery_province",
            "delivery_city",
            "delivery_address",
        ):
            with self.subTest(field=field):
                self.assert_rejected(**self.online(**{field: ""}))

    def test_online_postal_code_optional(self):
        self.build(**self.online(delivery_postal_code=""))

    def test_online_phone_and_methods_optional(self):
        invoice = self.build(
            **self.online(
                buyer_phone="",
                shipping_method="",
                payment_method="",
            )
        )
        self.assertEqual(invoice.shipping_method, "")

    def test_online_keeps_methods(self):
        invoice = self.build(
            **self.online(
                buyer_phone="09121234567",
                shipping_method="Courier",
                payment_method="Online",
            )
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.buyer_phone, "09121234567")
        self.assertEqual(invoice.shipping_method, "Courier")
        self.assertEqual(invoice.payment_method, "Online")

    def test_online_fields_rejected_on_store_kind(self):
        for field in (
            "buyer_phone",
            "shipping_method",
            "payment_method",
        ):
            with self.subTest(field=field):
                self.assert_rejected(**{field: "x"})

    def test_online_keeps_buyer_name_copy(self):
        invoice = self.build(**self.online())
        self.user.first_name = "Changed"
        self.user.save()
        invoice.refresh_from_db()
        self.assertEqual(invoice.buyer_name, "Ali Rezaei")

    def test_buyer_name_rejected_on_store_kind(self):
        self.assert_rejected(buyer_name="Ali")
        self.assert_rejected(kind=rules.KIND_POS, buyer_name="Ali")
        self.assert_rejected(
            kind=rules.KIND_PURCHASE, buyer_name="Ali"
        )

    def test_number_unique_per_store_and_kind(self):
        self.build()
        self.assert_rejected()
        self.build(kind=rules.KIND_POS)
        self.build(store=self.other_store)
        self.assertEqual(Invoice.objects.count(), 3)

    def test_platform_number_unique(self):
        self.build(**self.online())
        self.assert_rejected(**self.online())
        self.build(**self.online(number=2))
        self.assertEqual(Invoice.objects.count(), 2)

    def test_number_zero_rejected(self):
        self.assert_rejected(number=0)

    def test_negative_amount_rejected(self):
        self.assert_rejected(
            subtotal=-10, discount_total=0, tax_total=0, total=-10
        )

    def test_total_must_match_parts(self):
        self.assert_rejected(total=991)

    def test_invalid_kind_rejected(self):
        self.assert_rejected(kind="other")

    def test_invalid_status_rejected(self):
        self.assert_rejected(status="other")

    def test_big_amounts_fit(self):
        big = 10**18
        invoice = self.build(
            subtotal=big, discount_total=0, tax_total=0, total=big
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.total, big)

    def test_invoice_cannot_be_deleted(self):
        invoice = self.build()
        with self.assertRaises(RuntimeError):
            invoice.delete()
        with self.assertRaises(RuntimeError):
            Invoice.objects.all().delete()
        self.assertEqual(Invoice.objects.count(), 1)


class InvoiceLineModelTests(InvoiceModelBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.invoice = cls.build()
        cls.variant = make_variant(make_product(created_by=cls.user))

    def make_line(self, **extra):
        values = {
            "invoice": self.invoice,
            "position": 1,
            "variant": self.variant,
            "product_name": "Item",
            "quantity": Decimal("2"),
            "unit_price": 500,
            "line_total": 1000,
        }
        values.update(extra)
        return InvoiceLine.objects.create(**values)

    def assert_rejected(self, **extra):
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.make_line(**extra)

    def test_defaults(self):
        line = self.make_line()
        line.refresh_from_db()
        self.assertIsNone(line.seller_store)
        self.assertEqual(line.discount_amount, 0)
        self.assertEqual(line.tax_amount, 0)
        self.assertEqual(line.tax_percent, Decimal("0"))
        for field in (
            "variant_name",
            "sku",
            "unit_name",
            "seller_store_name",
        ):
            self.assertEqual(getattr(line, field), "", field)

    def test_quantity_keeps_three_decimals(self):
        line = self.make_line(quantity=Decimal("1.250"))
        line.refresh_from_db()
        self.assertEqual(line.quantity, Decimal("1.25"))

    def test_position_unique_per_invoice(self):
        self.make_line()
        self.assert_rejected()
        self.make_line(position=2)
        self.assertEqual(self.invoice.lines.count(), 2)

    def test_position_zero_rejected(self):
        self.assert_rejected(position=0)

    def test_quantity_zero_rejected(self):
        self.assert_rejected(quantity=Decimal("0"))

    def test_negative_price_rejected(self):
        self.assert_rejected(unit_price=-1)

    def test_tax_percent_over_100_rejected(self):
        self.assert_rejected(tax_percent=Decimal("100.01"))
        line = self.make_line(tax_percent=Decimal("100.00"))
        self.assertEqual(line.tax_percent, Decimal("100.00"))

    def test_seller_store_is_kept(self):
        line = self.make_line(
            seller_store=self.other_store, seller_store_name="Shop B"
        )
        line.refresh_from_db()
        self.assertEqual(line.seller_store, self.other_store)
        self.assertEqual(line.seller_store_name, "Shop B")

    def test_line_cannot_be_updated_or_deleted(self):
        line = self.make_line()
        line.quantity = Decimal("5")
        with self.assertRaises(RuntimeError):
            line.save()
        with self.assertRaises(RuntimeError):
            line.delete()
        rows = InvoiceLine.objects.filter(pk=line.pk)
        with self.assertRaises(RuntimeError):
            rows.update(unit_price=1)
        with self.assertRaises(RuntimeError):
            rows.delete()
        line.refresh_from_db()
        self.assertEqual(line.quantity, Decimal("2"))

    def test_bulk_create_is_allowed(self):
        rows = [
            InvoiceLine(
                invoice=self.invoice,
                position=n,
                variant=self.variant,
                product_name="Item",
                quantity=Decimal("1"),
                unit_price=10,
                line_total=10,
            )
            for n in (1, 2)
        ]
        InvoiceLine.objects.bulk_create(rows)
        self.assertEqual(self.invoice.lines.count(), 2)


class InvoiceCounterModelTests(InvoiceModelBase):
    def assert_rejected(self, **values):
        with self.assertRaises(IntegrityError), transaction.atomic():
            InvoiceCounter.objects.create(**values)

    def test_default_last_number_is_zero(self):
        counter = InvoiceCounter.objects.create(
            store=self.store, kind=rules.KIND_SALE
        )
        self.assertEqual(counter.last_number, 0)

    def test_unique_per_store_and_kind(self):
        InvoiceCounter.objects.create(
            store=self.store, kind=rules.KIND_SALE
        )
        self.assert_rejected(store=self.store, kind=rules.KIND_SALE)
        InvoiceCounter.objects.create(
            store=self.store, kind=rules.KIND_POS
        )
        InvoiceCounter.objects.create(
            store=self.other_store, kind=rules.KIND_SALE
        )
        self.assertEqual(InvoiceCounter.objects.count(), 3)

    def test_platform_counter_unique(self):
        InvoiceCounter.objects.create(store=None, kind=rules.KIND_ONLINE)
        self.assert_rejected(store=None, kind=rules.KIND_ONLINE)

    def test_scope_must_match_kind(self):
        self.assert_rejected(store=None, kind=rules.KIND_SALE)
        self.assert_rejected(store=self.store, kind=rules.KIND_ONLINE)


class PlatformProfileModelTests(TestCase):
    def test_defaults(self):
        profile = PlatformProfile.objects.create(name="Platform")
        profile.refresh_from_db()
        self.assertEqual(profile.pk, 1)
        self.assertEqual(profile.print_config, {})
        self.assertEqual(profile.economic_code, "")
        self.assertFalse(profile.logo)
        self.assertEqual(str(profile), "Platform")

    def test_second_row_rejected(self):
        PlatformProfile.objects.create(name="Platform")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlatformProfile.objects.create(name="Other")
        with self.assertRaises(IntegrityError), transaction.atomic():
            PlatformProfile.objects.create(id=2, name="Other")
        self.assertEqual(PlatformProfile.objects.count(), 1)