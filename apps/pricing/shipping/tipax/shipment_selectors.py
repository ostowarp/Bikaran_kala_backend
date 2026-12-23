"""Read helpers for the Tipax shipment of an online invoice.

The view checks the permission first. These helpers only read and
never touch the network. A rule problem is raised before any call.
"""

from rest_framework.exceptions import NotFound

from apps.invoices.selectors import seller_lines
from apps.pricing.models import TipaxShipment

from .shipment_rules import ShipmentRuleError

INVOICE_NOT_FOUND = (
    "\u0641\u0627\u06a9\u062a\u0648\u0631 "
    "\u067e\u06cc\u062f\u0627 "
    "\u0646\u0634\u062f."
)
MSG_NO_WAREHOUSE = (
    "\u062e\u0637 \u0641\u0627\u06a9\u062a\u0648\u0631 "
    "\u0627\u0646\u0628\u0627\u0631 \u0646\u062f\u0627\u0631\u062f."
)
MSG_MIXED_WAREHOUSES = (
    "\u062e\u0637\u0648\u0637 \u0641\u0627\u06a9\u062a\u0648\u0631 "
    "\u0628\u0627\u06cc\u062f \u0627\u0632 \u06cc\u06a9 "
    "\u0627\u0646\u0628\u0627\u0631 \u0628\u0627\u0634\u0646\u062f."
)
MSG_FOREIGN_WAREHOUSE = (
    "\u0627\u0646\u0628\u0627\u0631 \u0645\u0628\u062f\u0623 "
    "\u0628\u0627\u06cc\u062f \u0645\u062a\u0639\u0644\u0642 "
    "\u0628\u0647 \u0647\u0645\u06cc\u0646 "
    "\u0641\u0631\u0648\u0634\u06af\u0627\u0647 \u0628\u0627\u0634\u062f."
)
MSG_NO_VARIANT = (
    "\u0647\u0645\u0647\u200c\u06cc \u062e\u0637\u0648\u0637 "
    "\u0628\u0627\u06cc\u062f \u06a9\u0627\u0644\u0627 "
    "\u062f\u0627\u0634\u062a\u0647 \u0628\u0627\u0634\u0646\u062f."
)
MSG_NO_WEIGHT = (
    "\u0648\u0632\u0646 \u06a9\u0627\u0644\u0627 "
    "\u062b\u0628\u062a \u0646\u0634\u062f\u0647 "
    "\u0627\u0633\u062a."
)
MSG_NO_SIZE = (
    "\u0637\u0648\u0644 \u0648 \u0639\u0631\u0636 "
    "\u06a9\u0627\u0644\u0627 \u0644\u0627\u0632\u0645 "
    "\u0627\u0633\u062a."
)


def latest_shipment(invoice, store):
    """The newest shipment row of this store for this invoice."""
    return TipaxShipment.objects.filter(
        invoice=invoice, store=store
    ).first()


def _origin_warehouse(lines):
    """The one warehouse of all lines, or raise a rule error."""
    warehouses = set()
    for line in lines:
        if line.warehouse is None:
            raise ShipmentRuleError(MSG_NO_WAREHOUSE)
        warehouses.add(line.warehouse)
    if len(warehouses) != 1:
        raise ShipmentRuleError(MSG_MIXED_WAREHOUSES)
    return warehouses.pop()


def _lines_and_warehouse(invoice, store, related):
    """The active lines of this store and their one warehouse."""
    active = seller_lines(invoice, store).filter(cancel__isnull=True)
    lines = list(active.select_related(*related))
    if not lines:
        raise NotFound(INVOICE_NOT_FOUND)
    warehouse = _origin_warehouse(lines)
    if warehouse.store_id != store.pk:
        raise ShipmentRuleError(MSG_FOREIGN_WAREHOUSE)
    return lines, warehouse


def _item(line):
    variant = line.variant
    if variant is None:
        raise ShipmentRuleError(MSG_NO_VARIANT)
    if variant.weight_grams is None:
        raise ShipmentRuleError(MSG_NO_WEIGHT)
    if variant.length_mm is None or variant.width_mm is None:
        raise ShipmentRuleError(MSG_NO_SIZE)
    return {
        "name": line.product_name,
        "weight_grams": variant.weight_grams,
        "length_mm": variant.length_mm,
        "width_mm": variant.width_mm,
        "height_mm": variant.height_mm,
        "quantity": line.quantity,
        "line_total": line.line_total,
    }


def collect_parcel(invoice, store):
    """Return (items, warehouse) for the lines of this store.

    items is ready for shipment_rules.package_data. A line without a
    variant or weight stops the registration with a 400 error.
    """
    lines, warehouse = _lines_and_warehouse(
        invoice, store, ("variant", "warehouse")
    )
    return [_item(line) for line in lines], warehouse


def find_origin_warehouse(invoice, store):
    """The origin warehouse of the lines of this store.

    Like collect_parcel but without the variant checks. Used when a
    pending row is tried again.
    """
    return _lines_and_warehouse(invoice, store, ("warehouse",))[1]