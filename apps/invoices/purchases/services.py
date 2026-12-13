"""Create a purchase invoice from the ids of an API body."""
from rest_framework.exceptions import ValidationError

from apps.invoices import rules
from apps.invoices import services as invoice_services

from . import selectors


def _error(field, message):
    return ValidationError({field: [message]})


def _read_lines(rows):
    """Turn the variant ids of the body into variants."""
    variants = selectors.find_variants({row["variant_id"] for row in rows})
    lines, errors = [], []
    for number, row in enumerate(rows, start=1):
        variant = variants.get(row["variant_id"])
        if variant is None:
            errors.append(f"ردیف {number}: کالا پیدا نشد.")
            continue
        line = {
            "variant": variant,
            "quantity": row["quantity"],
            "unit_price": row["unit_price"],
        }
        if "discount_amount" in row:
            line["discount_amount"] = row["discount_amount"]
        lines.append(line)
    if errors:
        raise ValidationError({"lines": errors})
    return lines


def create_purchase_invoice(*, actor, store, data):
    """Issue a purchase invoice. No stock change and no permission check."""
    warehouse = selectors.find_warehouse(store, data["warehouse_id"])
    if warehouse is None:
        raise _error("warehouse_id", "انبار پیدا نشد.")
    party = None
    party_id = data.get("party_id")
    if party_id is not None:
        party = selectors.find_supplier(store, party_id)
        if party is None:
            raise _error("party_id", "تأمین‌کننده پیدا نشد.")
    return invoice_services.issue_invoice(
        actor=actor,
        kind=rules.KIND_PURCHASE,
        store=store,
        warehouse=warehouse,
        party=party,
        lines=_read_lines(data["lines"]),
        note=data.get("note", ""),
    )