"""Tests of the Idempotency-Key of the online order place."""
from unittest import mock

from django.db import IntegrityError, transaction
from django.test import SimpleTestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.inventory.models import StockMovement
from apps.invoices.models import Invoice, OnlineOrderKey
from apps.invoices.online import gateway, idempotency, placing
from apps.invoices.online.errors import (
    IdempotencyKeyReused,
    InvalidIdempotencyKey,
    PaymentFailed,
    PriceChanged,
)
from apps.invoices.tests.api_base import client_for
from apps.invoices.tests.test_online_place import PlaceBase
from apps.invoices.tests.test_online_place_api import PlaceApiBase

KEY = "order-key-0001"
OTHER_KEY = "order-key-0002"
BAD_KEYS = ("", "a" * 7, "a" * 65, "has space 1234", "key!@#$%^&*")


class CleanKeyTests(SimpleTestCase):
    def test_missing_header_is_no_key(self):
        self.assertIsNone(idempotency.clean_key(None))

    def test_good_keys_are_kept(self):
        for key in ("a" * 8, "A" * 64, "Ab-9_Zz-0123", KEY):
            with self.subTest(key=key):
                self.assertEqual(idempotency.clean_key(key), key)

    def test_bad_keys_are_refused(self):
        bad = BAD_KEYS + ("abc12345\n", "\u06a9\u0644\u06cc\u062f12345678")
        for key in bad:
            with self.subTest(key=key):
                with self.assertRaises(InvalidIdempotencyKey):
                    idempotency.clean_key(key)


class DigestTests(SimpleTestCase):
    def test_same_request_gives_the_same_digest(self):
        one = idempotency.request_digest({"a": 1, "b": 2}, [{"x": 1}], 5)
        two = idempotency.request_digest({"b": 2, "a": 1}, [{"x": 1}], 5)
        self.assertEqual(one, two)
        self.assertEqual(len(one), 64)

    def test_any_change_changes_the_digest(self):
        base = idempotency.request_digest({"a": 1}, [{"x": 1}], 5)
        others = (
            ({"a": 2}, [{"x": 1}], 5),
            ({"a": 1}, [{"x": 2}], 5),
            ({"a": 1}, [{"x": 1}, {"x": 1}], 5),
            ({"a": 1}, [{"x": 1}], 6),
        )
        for args in others:
            with self.subTest(args=args):
                digest = idempotency.request_digest(*args)
                self.assertNotEqual(digest, base)


class OnceBase(PlaceBase):
    def once(
        self, key=KEY, rows=None, total=240000, buyer=None, receiver=None
    ):
        if rows is None:
            rows = [self.item_row(quantity=2)]
        return idempotency.place_once(
            buyer=buyer or self.buyer,
            receiver=receiver or dict(self.receiver),
            rows=rows,
            expected_total=total,
            key=key,
        )

    def assert_one_order(self):
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(StockMovement.objects.count(), 1)
        self.assertEqual(self.left(), 8)
        paid = AuditLog.objects.filter(action=placing.PAID)
        self.assertEqual(paid.count(), 1)


class PlaceOnceTests(OnceBase):
    def test_first_call_places_and_saves_the_key(self):
        rows = [self.item_row(quantity=2)]
        invoice, reference, replayed = self.once(rows=rows)
        self.assertFalse(replayed)
        self.assertEqual(reference, f"mock-invoice-{invoice.pk}")
        self.assert_one_order()
        row = OnlineOrderKey.objects.get()
        self.assertEqual(row.buyer_id, self.buyer.pk)
        self.assertEqual(row.key, KEY)
        self.assertEqual(row.invoice_id, invoice.pk)
        self.assertEqual(row.payment_reference, reference)
        digest = idempotency.request_digest(
            dict(self.receiver), rows, 240000
        )
        self.assertEqual(row.request_hash, digest)

    def test_same_key_gives_back_the_first_order(self):
        first, reference, _replayed = self.once()
        second, again, replayed = self.once()
        self.assertTrue(replayed)
        self.assertEqual(second.pk, first.pk)
        self.assertEqual(again, reference)
        self.assertEqual(OnlineOrderKey.objects.count(), 1)
        self.assert_one_order()

    def test_replay_does_not_place_again(self):
        self.once()
        with mock.patch.object(placing, "place_checkout") as fake:
            self.once()
        fake.assert_not_called()

    def test_another_request_with_the_same_key_is_refused(self):
        self.once()
        other = dict(self.receiver, name="someone else")
        cases = (
            {"total": 240001},
            {"rows": [self.item_row(quantity=3)], "total": 340000},
            {"receiver": other},
        )
        for case in cases:
            with self.subTest(case=sorted(case)):
                with self.assertRaises(IdempotencyKeyReused):
                    self.once(**case)
        self.assertEqual(OnlineOrderKey.objects.count(), 1)
        self.assert_one_order()

    def test_another_key_is_another_order(self):
        first, _ref, _replayed = self.once()
        second, _ref, replayed = self.once(key=OTHER_KEY)
        self.assertFalse(replayed)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(Invoice.objects.count(), 2)
        self.assertEqual(OnlineOrderKey.objects.count(), 2)
        self.assertEqual(self.left(), 6)

    def test_two_buyers_may_use_the_same_key(self):
        other = make_user()
        first, _ref, one = self.once()
        second, _ref, two = self.once(buyer=other)
        self.assertFalse(one)
        self.assertFalse(two)
        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(second.buyer_id, other.pk)
        self.assertEqual(OnlineOrderKey.objects.count(), 2)
        self.assertEqual(self.left(), 6)


class FailureTests(OnceBase):
    def assert_free_to_try_again(self):
        self.assert_nothing_saved()
        self.assertEqual(OnlineOrderKey.objects.count(), 0)
        invoice, _ref, replayed = self.once()
        self.assertFalse(replayed)
        self.assertEqual(OnlineOrderKey.objects.get().invoice_id, invoice.pk)
        self.assert_one_order()

    def test_changed_price_leaves_no_key(self):
        with self.assertRaises(PriceChanged):
            self.once(total=1)
        self.assert_free_to_try_again()

    def test_refused_payment_leaves_no_key(self):
        with mock.patch.object(
            gateway.MockGateway, "charge", side_effect=PaymentFailed()
        ):
            with self.assertRaises(PaymentFailed):
                self.once()
        self.assert_free_to_try_again()

    def test_stock_refusal_leaves_no_key(self):
        with self.break_stock():
            with self.assertRaises(ValidationError):
                self.once()
        self.assert_free_to_try_again()

    def test_key_is_saved_in_the_transaction_of_the_order(self):
        with mock.patch.object(
            OnlineOrderKey.objects,
            "create",
            side_effect=RuntimeError("boom"),
        ):
            with self.assertRaises(RuntimeError):
                self.once()
        self.assert_free_to_try_again()


class LockTests(OnceBase):
    def test_lock_comes_before_the_order(self):
        order = []
        real = placing.place_checkout

        def fake_place(**kwargs):
            order.append("place")
            return real(**kwargs)

        with mock.patch.object(
            idempotency,
            "_lock",
            side_effect=lambda buyer, key: order.append("lock"),
        ):
            with mock.patch.object(
                placing, "place_checkout", side_effect=fake_place
            ):
                self.once()
        self.assertEqual(order, ["lock", "place"])

    def test_lock_is_taken_for_the_buyer_and_the_key(self):
        with mock.patch.object(idempotency, "_lock") as lock:
            self.once()
            self.once()
        self.assertEqual(lock.call_count, 2)
        lock.assert_called_with(self.buyer, KEY)

    def test_real_lock_runs_on_the_database(self):
        with transaction.atomic():
            idempotency._lock(self.buyer, KEY)
            idempotency._lock(self.buyer, KEY)


class KeyModelTests(OnceBase):
    def test_a_saved_key_cannot_be_changed_or_deleted(self):
        self.once()
        row = OnlineOrderKey.objects.get()
        row.key = "order-key-9999"
        with self.assertRaises(RuntimeError):
            row.save()
        with self.assertRaises(RuntimeError):
            row.delete()
        self.assertEqual(OnlineOrderKey.objects.get().key, KEY)

    def test_buyer_and_key_are_unique(self):
        self.once()
        invoice, reference = self.place([self.item_row(quantity=2)])
        with self.assertRaises(IntegrityError), transaction.atomic():
            OnlineOrderKey.objects.create(
                buyer=self.buyer,
                key=KEY,
                request_hash="0" * 64,
                invoice=invoice,
                payment_reference=reference,
            )


class ApiOnceBase(PlaceApiBase):
    def send(self, body=None, key=KEY, user=None):
        body = self.body() if body is None else body
        extra = {} if key is None else {"HTTP_IDEMPOTENCY_KEY": key}
        client = client_for(user or self.buyer)
        return client.post(self.url, body, format="json", **extra)

    def assert_free_to_try_again(self):
        self.assert_nothing_saved()
        self.assertEqual(OnlineOrderKey.objects.count(), 0)
        response = self.send()
        self.assertEqual(response.status_code, 201)
        self.assertEqual(OnlineOrderKey.objects.count(), 1)


class ApiReplayTests(ApiOnceBase):
    def test_without_the_header_nothing_changes(self):
        first = self.send(key=None)
        second = self.send(key=None)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertFalse(second.has_header("Idempotent-Replay"))
        self.assertEqual(Invoice.objects.count(), 2)
        self.assertEqual(OnlineOrderKey.objects.count(), 0)

    def test_first_request_is_201_without_the_replay_header(self):
        response = self.send()
        self.assertEqual(response.status_code, 201)
        self.assertFalse(response.has_header("Idempotent-Replay"))
        self.assertEqual(OnlineOrderKey.objects.get().key, KEY)

    def test_repeat_is_200_with_the_same_order(self):
        first = self.send()
        second = self.send()
        self.assertEqual(second.status_code, 200)
        self.assertEqual(second["Idempotent-Replay"], "true")
        self.assertEqual(second.json(), first.json())
        self.assertEqual(set(second.json()), set(first.json()))

    def test_repeat_takes_nothing_again(self):
        self.send()
        self.send()
        self.send()
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(StockMovement.objects.count(), 1)
        self.assertEqual(self.left(), 8)
        paid = AuditLog.objects.filter(action=placing.PAID)
        self.assertEqual(paid.count(), 1)

    def test_another_body_with_the_same_key_is_422(self):
        self.send()
        bodies = (
            self.body(total=240001),
            self.body([self.item_row(quantity=3)], 340000),
        )
        for body in bodies:
            with self.subTest(total=body["expected_total"]):
                response = self.send(body)
                self.assertEqual(response.status_code, 422)
                error = response.json()["error"]
                self.assertEqual(error["code"], "idempotency_key_reused")
        self.assertEqual(Invoice.objects.count(), 1)
        self.assertEqual(self.left(), 8)

    def test_two_buyers_may_use_the_same_key(self):
        other = make_user()
        first = self.send()
        second = self.send(user=other)
        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(first.json()["id"], second.json()["id"])
        self.assertEqual(OnlineOrderKey.objects.count(), 2)


class ApiBadKeyTests(ApiOnceBase):
    def test_bad_key_is_400(self):
        for key in BAD_KEYS:
            with self.subTest(key=key):
                response = self.send(key=key)
                self.assertEqual(response.status_code, 400)
                error = response.json()["error"]
                self.assertEqual(error["code"], "invalid_idempotency_key")
                self.assert_nothing_saved()
                self.assertEqual(OnlineOrderKey.objects.count(), 0)


class ApiFailureTests(ApiOnceBase):
    def test_changed_total_leaves_no_key(self):
        response = self.send(self.body(total=239999))
        self.assertEqual(response.status_code, 409)
        self.assert_free_to_try_again()

    def test_refused_payment_leaves_no_key(self):
        with mock.patch.object(
            gateway.MockGateway, "charge", side_effect=PaymentFailed()
        ):
            response = self.send()
        self.assertEqual(response.status_code, 402)
        self.assert_free_to_try_again()

    def test_short_stock_leaves_no_key(self):
        response = self.send(self.body([self.item_row(quantity=11)]))
        self.assertEqual(response.status_code, 400)
        self.assert_free_to_try_again()

    def test_invalid_body_leaves_no_key(self):
        body = self.body()
        del body["expected_total"]
        response = self.send(body)
        self.assertEqual(response.status_code, 400)
        self.assert_free_to_try_again()