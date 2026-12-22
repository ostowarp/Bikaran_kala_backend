"""Tests of issue_invoice for online invoices: header, buyer, receiver."""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.inventory.models import Warehouse
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices import rules, services
from apps.invoices.models import Invoice, InvoiceCounter, PlatformProfile
from apps.invoices.tests.test_services_header import HeaderBase
from apps.stores.models import Store


class OnlineBase(HeaderBase):
    """The platform profile, a buyer and a valid receiver."""

    def setUp(self):
        super().setUp()
        PlatformProfile.objects.create(
            name="Bikaran",
            address="HQ Street",
            phone="02112345678",
            postal_code="1234567890",
        )
        self.buyer = make_user()
        self.receiver = {
            "name": "Reza Ahmadi",
            "phone": "09121234567",
            "province": "Tehran",
            "city": "Tehran",
            "address": "Valiasr St 10",
            "postal_code": "1234567890",
        }

    def online_line(self, variant=None, seller=None, unit_price=100000):
        return self.line(
            variant or self.variant,
            unit_price=unit_price,
            seller_store=seller or self.store,
        )

    def issue_online(self, lines=None, **extra):
        values = {
            "store": None,
            "buyer": self.buyer,
            "receiver": dict(self.receiver),
        }
        values.update(extra)
        lines = lines or [self.online_line()]
        return self.issue(lines, kind=rules.KIND_ONLINE, **values)

    def reject_online(self, key, lines=None, **extra):
        """Fails under `key`, leaves nothing; returns the messages."""
        with self.assertRaises(ValidationError) as ctx:
            self.issue_online(lines, **extra)
        self.assertEqual(list(ctx.exception.detail), [key])
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)
        return [str(text) for text in ctx.exception.detail[key]]


class OnlineHeaderTests(OnlineBase):
    def test_header_shows_the_platform_not_the_seller(self):
        Store.objects.filter(pk=self.store.pk).update(address="Seller St")
        invoice = self.issue_online()
        invoice.refresh_from_db()
        self.assertEqual(invoice.kind, rules.KIND_ONLINE)
        self.assertEqual(invoice.issuer_type, rules.ISSUER_PLATFORM)
        self.assertEqual(invoice.status, rules.STATUS_ISSUED)
        self.assertEqual(invoice.number, 1)
        self.assertIsNone(invoice.store)
        self.assertIsNone(invoice.party)
        self.assertEqual(invoice.buyer, self.buyer)
        self.assertIsNone(invoice.warehouse)
        self.assertEqual(invoice.lines.get().warehouse, self.warehouse)
        self.assertEqual(invoice.created_by, self.actor)
        self.assertEqual(invoice.issuer_name, "Bikaran")
        self.assertEqual(invoice.issuer_address, "HQ Street")
        self.assertEqual(invoice.issuer_phone, "02112345678")
        self.assertEqual(invoice.issuer_postal_code, "1234567890")
        line = invoice.lines.get()
        self.assertEqual(line.seller_store, self.store)
        self.assertEqual(line.seller_store_name, self.store.name)

    def test_platform_counter_is_separate_from_the_stores(self):
        first = self.issue_online().number
        second = self.issue_online().number
        sale = self.issue_one().number
        self.assertEqual((first, second, sale), (1, 2, 1))

    def test_missing_platform_profile_is_rejected(self):
        PlatformProfile.objects.all().delete()
        self.reject_online("invoice")

    def test_blank_platform_name_is_rejected(self):
        PlatformProfile.objects.update(name="   ")
        self.reject_online("invoice")

    def test_online_invoice_has_no_issuer_store(self):
        self.reject_online("invoice", store=self.store)

    def test_buyer_is_required(self):
        self.reject_online("invoice", buyer=None)

    def test_party_is_not_allowed(self):
        self.reject_online("invoice", party=self.make_party_of())

    def test_inactive_warehouse_is_rejected(self):
        spare = make_warehouse(self.store, name="Spare")
        Warehouse.objects.filter(pk=spare.pk).update(is_active=False)
        spare.refresh_from_db()
        self.reject_online("lines", warehouse=spare)

    def test_note_is_trimmed(self):
        self.assertEqual(self.issue_online(note=" hi ").note, "hi")

    def test_audit_event_has_no_store(self):
        with patch("apps.invoices.services.log_event") as logged:
            invoice = self.issue_online()
        logged.assert_called_once()
        call = logged.call_args.kwargs
        self.assertEqual(call["action"], services.ISSUED)
        self.assertEqual(call["actor"], self.actor)
        self.assertIsNone(call["store"])
        self.assertEqual(call["target"], invoice)
        expected = {
            "kind": rules.KIND_ONLINE,
            "number": 1,
            "line_count": 1,
            "total": 100000,
            "shipping_total": 0,
        }
        self.assertEqual(call["metadata"], expected)


class OnlineBuyerTests(OnlineBase):
    def test_buyer_name_and_phone_are_frozen_copies(self):
        users = get_user_model().objects
        users.filter(pk=self.buyer.pk).update(
            first_name="Sara", last_name="Karimi"
        )
        self.buyer.refresh_from_db()
        invoice = self.issue_online()
        users.filter(pk=self.buyer.pk).update(
            first_name="Other", phone_number="09350000001"
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.buyer_name, "Sara Karimi")
        self.assertEqual(invoice.buyer_phone, self.buyer.phone_number)

    def test_buyer_without_a_name_is_allowed(self):
        invoice = self.issue_online()
        self.assertEqual(invoice.buyer_name, "")

    def test_buyer_without_a_phone_is_allowed(self):
        get_user_model().objects.filter(pk=self.buyer.pk).update(
            phone_number=None, email="buyer@example.com"
        )
        self.buyer.refresh_from_db()
        invoice = self.issue_online()
        self.assertEqual(invoice.buyer_phone, "")

    def test_other_kinds_reject_a_buyer(self):
        self.assert_rejected("invoice", buyer=self.buyer)


class OnlineReceiverTests(OnlineBase):
    def test_receiver_is_saved_with_a_clean_mobile(self):
        receiver = dict(self.receiver, phone="+989121234567")
        invoice = self.issue_online(receiver=receiver)
        invoice.refresh_from_db()
        self.assertEqual(invoice.counterparty_name, "Reza Ahmadi")
        self.assertEqual(invoice.counterparty_phone, "09121234567")
        self.assertEqual(invoice.delivery_province, "Tehran")
        self.assertEqual(invoice.delivery_city, "Tehran")
        self.assertEqual(invoice.delivery_address, "Valiasr St 10")
        self.assertEqual(invoice.delivery_postal_code, "1234567890")

    def test_postal_code_is_optional(self):
        receiver = dict(self.receiver)
        del receiver["postal_code"]
        invoice = self.issue_online(receiver=receiver)
        self.assertEqual(invoice.delivery_postal_code, "")

    def test_receiver_is_required(self):
        for receiver in (None, "text", {}):
            with self.subTest(receiver=receiver):
                self.reject_online("receiver", receiver=receiver)

    def test_each_required_field_is_checked(self):
        keys = ("name", "phone", "province", "city", "address")
        for key in keys:
            with self.subTest(key=key):
                receiver = dict(self.receiver)
                del receiver[key]
                self.reject_online("receiver", receiver=receiver)

    def test_phone_must_be_a_mobile(self):
        for phone in ("0912", "02112345678", "abc"):
            with self.subTest(phone=phone):
                receiver = dict(self.receiver, phone=phone)
                self.reject_online("receiver", receiver=receiver)

    def test_unknown_receiver_key_is_rejected(self):
        receiver = dict(self.receiver, email="a@b.c")
        self.reject_online("receiver", receiver=receiver)

    def test_methods_are_saved_and_trimmed(self):
        invoice = self.issue_online(
            shipping_method="  Post  ", payment_method=" Cash "
        )
        invoice.refresh_from_db()
        self.assertEqual(invoice.shipping_method, "Post")
        self.assertEqual(invoice.payment_method, "Cash")

    def test_too_long_method_is_rejected(self):
        for key in ("shipping_method", "payment_method"):
            with self.subTest(key=key):
                long_text = "x" * (rules.MAX_METHOD_LENGTH + 1)
                self.reject_online(key, **{key: long_text})

    def test_other_kinds_reject_methods(self):
        for key in ("shipping_method", "payment_method"):
            with self.subTest(key=key):
                self.assert_rejected("invoice", **{key: "x"})