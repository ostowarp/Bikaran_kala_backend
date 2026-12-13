"""Read queries of the invoices.

There is no permission check here. The view checks the permission first
and then calls one of these functions. Each function only draws the
border of what may be seen. Paging is done by the view.
"""
from django.db.models import Count, Exists, OuterRef, Q, Sum

from apps.catalog.common.text import split_search_terms
from apps.sellers.validators import normalize_digits

from . import rules
from .models import Invoice, InvoiceLine

SALE_KINDS = (rules.KIND_SALE, rules.KIND_POS)
STORE_KINDS = (rules.KIND_SALE, rules.KIND_POS, rules.KIND_PURCHASE)

# Every search word is looked up in these fields (case-insensitive).
# On an online invoice they hold the receiver.
SEARCH_FIELDS = ("counterparty_name", "counterparty_phone")


def _word_filter(word):
    # Persian and Arabic digits are also tried as English digits.
    variants = {word, normalize_digits(word)}
    match = Q()
    for field in SEARCH_FIELDS:
        for variant in variants:
            match |= Q(**{f"{field}__icontains": variant})
    return match


def _filtered(
    rows,
    *,
    number=None,
    status=None,
    issued_from=None,
    issued_to=None,
    search=None,
):
    """Apply the optional filters that every list shares.

    issued_from and issued_to are datetimes and both ends are included.
    All words of search must match (AND); each word may match any of
    SEARCH_FIELDS (OR). An unknown filter name raises TypeError.
    """
    if number is not None:
        rows = rows.filter(number=number)
    if status is not None:
        rows = rows.filter(status=status)
    if issued_from is not None:
        rows = rows.filter(issued_at__gte=issued_from)
    if issued_to is not None:
        rows = rows.filter(issued_at__lte=issued_to)
    for word in split_search_terms(search):
        rows = rows.filter(_word_filter(word))
    return rows


def _sold_by(store):
    """True for an invoice that has at least one line of this seller."""
    lines = InvoiceLine.objects.filter(
        invoice=OuterRef("pk"), seller_store=store
    )
    return Exists(lines)


def _online():
    return Invoice.objects.filter(kind=rules.KIND_ONLINE)


def list_sale_invoices(
    store, *, party_id=None, kinds=SALE_KINDS, **filters
):
    """Sale and POS invoices of one store, newest first.

    kinds picks which of SALE_KINDS to show; the default is both.
    """
    kinds = tuple(kinds)
    if not set(kinds) <= set(SALE_KINDS):
        raise ValueError("kinds must be kinds of sale invoices.")
    rows = Invoice.objects.filter(store=store, kind__in=kinds)
    if party_id is not None:
        rows = rows.filter(party_id=party_id)
    return _filtered(rows, **filters)


def list_purchase_invoices(store, *, party_id=None, **filters):
    """Purchase invoices of one store, newest first."""
    rows = Invoice.objects.filter(store=store, kind=rules.KIND_PURCHASE)
    if party_id is not None:
        rows = rows.filter(party_id=party_id)
    return _filtered(rows, **filters)


def list_store_online_invoices(store, **filters):
    """Online invoices that have at least one line of this store."""
    return _filtered(_online().filter(_sold_by(store)), **filters)


def list_platform_online_invoices(**filters):
    """Every online invoice. Store invoices are never in this list."""
    return _filtered(_online(), **filters)


def list_buyer_online_invoices(user, **filters):
    """Online invoices of one buyer."""
    return _filtered(_online().filter(buyer=user), **filters)


def get_store_invoice(store, invoice_id, *, kinds):
    """One store invoice, or None when it is of another store or kind."""
    kinds = tuple(kinds)
    if not set(kinds) <= set(STORE_KINDS):
        raise ValueError("kinds must be kinds of store invoices.")
    return Invoice.objects.filter(
        store=store, kind__in=kinds, pk=invoice_id
    ).first()


def get_store_online_invoice(store, invoice_id):
    """An online invoice, only if it has a line of this store."""
    rows = _online().filter(_sold_by(store), pk=invoice_id)
    return rows.first()


def get_platform_online_invoice(invoice_id):
    return _online().filter(pk=invoice_id).first()


def get_buyer_online_invoice(user, invoice_id):
    return _online().filter(buyer=user, pk=invoice_id).first()


def seller_lines(invoice, store):
    """The lines of one seller on an invoice, in order."""
    return InvoiceLine.objects.filter(
        invoice=invoice, seller_store=store
    ).order_by("position")


def seller_share(invoice, store):
    """Totals of the goods of one seller, with the formula of issuing."""
    sums = seller_lines(invoice, store).aggregate(
        count=Count("pk"),
        discount=Sum("discount_amount"),
        tax=Sum("tax_amount"),
        total=Sum("line_total"),
    )
    discount = int(sums["discount"] or 0)
    tax = int(sums["tax"] or 0)
    total = int(sums["total"] or 0)
    return {
        "line_count": sums["count"],
        "discount_total": discount,
        "tax_total": tax,
        "total": total,
        "subtotal": total + discount - tax,
    }