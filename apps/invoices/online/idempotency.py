"""Place an online order once for one Idempotency-Key of one buyer.

The same key with the same order gives back the first order and takes
nothing again. The key is saved in the transaction of the order, so an
order that fails leaves no key and the buyer may try again.
"""
import hashlib
import json
import re

from django.db import connection, transaction

from apps.invoices.models import OnlineOrderKey

from . import placing
from .errors import IdempotencyKeyReused, InvalidIdempotencyKey

KEY_PATTERN = re.compile(r"[A-Za-z0-9_-]{8,64}")


def clean_key(raw):
    """Return the key; None when the header is missing."""
    if raw is None:
        return None
    if not KEY_PATTERN.fullmatch(raw):
        raise InvalidIdempotencyKey()
    return raw


def request_digest(receiver, rows, expected_total, coupon_code=None):
    body = json.dumps(
        {
            "receiver": receiver,
            "rows": rows,
            "total": expected_total,
            "coupon": coupon_code.upper() if coupon_code else None,
        },
        sort_keys=True,
        default=str,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _lock(buyer, key):
    """Make two requests of one buyer and key wait for each other."""
    raw = hashlib.sha256(f"{buyer.pk}:{key}".encode("utf-8")).digest()
    number = int.from_bytes(raw[:8], "big", signed=True)
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [number])


def place_once(*, buyer, receiver, rows, expected_total, key, coupon_code=None):
    """Return (invoice, reference, replayed)."""
    digest = request_digest(receiver, rows, expected_total, coupon_code)
    with transaction.atomic():
        _lock(buyer, key)
        saved = (
            OnlineOrderKey.objects.select_related("invoice")
            .filter(buyer=buyer, key=key)
            .first()
        )
        if saved is not None:
            if saved.request_hash != digest:
                raise IdempotencyKeyReused()
            return saved.invoice, saved.payment_reference, True
        invoice, reference = placing.place_checkout(
            buyer=buyer,
            receiver=receiver,
            rows=rows,
            expected_total=expected_total,
            coupon_code=coupon_code,
        )
        OnlineOrderKey.objects.create(
            buyer=buyer,
            key=key,
            request_hash=digest,
            invoice=invoice,
            payment_reference=reference,
        )
    return invoice, reference, False