"""Read queries of the parties. Everything starts from one store."""

from django.db.models import Q

from apps.catalog.common.text import (
    normalize_persian_text,
    split_search_terms,
)
from apps.sellers.validators import normalize_digits

from .models import Party

ROLE_CUSTOMER = "customer"
ROLE_SUPPLIER = "supplier"
ROLE_FIELDS = {
    ROLE_CUSTOMER: "is_customer",
    ROLE_SUPPLIER: "is_supplier",
}

# Every search word is looked up in these fields (case-insensitive).
SEARCH_FIELDS = ("name", "phone", "national_id", "legal_national_id")


def _in_role(store, role):
    return Party.objects.filter(store=store, **{ROLE_FIELDS[role]: True})


def _word_filter(word):
    # Persian and Arabic digits are also tried as English digits.
    variants = {word, normalize_digits(word)}
    match = Q()
    for field in SEARCH_FIELDS:
        for variant in variants:
            match |= Q(**{f"{field}__icontains": variant})
    return match


def list_parties(
    store,
    *,
    role,
    search=None,
    kind=None,
    is_active=None,
    tag=None,
):
    """Parties of one store that have this role.

    All words of search must match (AND); each word may match any of
    SEARCH_FIELDS (OR).
    """
    rows = _in_role(store, role)
    if kind is not None:
        rows = rows.filter(kind=kind)
    if is_active is not None:
        rows = rows.filter(is_active=is_active)
    if tag is not None:
        rows = rows.filter(tags__contains=[normalize_persian_text(tag)])
    for word in split_search_terms(search):
        rows = rows.filter(_word_filter(word))
    return rows


def get_party(store, party_id, *, role):
    """None when the row is of another store or has another role."""
    return _in_role(store, role).filter(pk=party_id).first()