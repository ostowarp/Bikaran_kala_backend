import itertools
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from apps.access.factories import make_store, make_user
from apps.pricing.models import Currency, ExchangeRate, TaxClass, TaxRate

_counter = itertools.count(1)


def get_base_currency():
    """ارز پایه (IRR) که migration داده ساخته است."""
    return Currency.objects.get(code="IRR")


def make_currency(code=None, **kwargs):
    n = next(_counter)
    values = {
        "name": f"ارز آزمایشی {n}",
        "symbol": "",
        "decimal_places": 2,
        "is_base": False,
        "is_active": True,
    }
    values.update(kwargs)
    return Currency.objects.create(code=code or f"C{n:03d}", **values)


def make_exchange_rate(
    currency=None, rate=Decimal("580000"), effective_from=None, created_by=None, note=""
):
    return ExchangeRate.objects.create(
        currency=currency or make_currency(),
        rate_to_irr=rate,
        effective_from=effective_from or timezone.now() - timedelta(minutes=1),
        created_by=created_by or make_user(),
        note=note,
    )


def make_tax_class(store=None, name=None, **kwargs):
    if store is None:
        _owner, store = make_store()
    n = next(_counter)
    return TaxClass.objects.create(store=store, name=name or f"طبقه {n}", **kwargs)


def make_tax_rate(
    tax_class=None,
    rate_percent_in_store=Decimal("10"),
    rate_percent_online=None,
    effective_from=None,
    created_by=None,
):
    if rate_percent_online is None:
        rate_percent_online = rate_percent_in_store
    return TaxRate.objects.create(
        tax_class=tax_class or make_tax_class(),
        rate_percent_in_store=rate_percent_in_store,
        rate_percent_online=rate_percent_online,
        effective_from=effective_from or timezone.now() - timedelta(minutes=1),
        created_by=created_by or make_user(),
    )