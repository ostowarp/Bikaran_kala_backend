"""JSON API of the Tipax shipment of one store for an online invoice."""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.invoices.selectors import get_store_online_invoice

from . import shipment_selectors, shipment_services
from .shipment_serializers import (
    TipaxShipmentRequestSerializer,
    TipaxShipmentSerializer,
)

SHIP_CODE = "orders.order.ship"
VIEW_CODE = "orders.order.view"
MSG_NO_INVOICE = "فاکتور پیدا نشد."
MSG_NO_SHIPMENT = "برای این فاکتور مرسوله‌ای ثبت نشده است."


def _get_invoice_or_404(store, invoice_id):
    invoice = get_store_online_invoice(store, invoice_id)
    if invoice is None:
        raise NotFound(MSG_NO_INVOICE)
    return invoice


class TipaxShipmentView(APIView):
    """Read or register the Tipax shipment of this store."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: TipaxShipmentSerializer})
    def get(self, request, store_id, invoice_id):
        store = get_store_with_permission(
            request.user, store_id, VIEW_CODE
        )
        invoice = _get_invoice_or_404(store, invoice_id)
        shipment = shipment_selectors.latest_shipment(invoice, store)
        if shipment is None:
            raise NotFound(MSG_NO_SHIPMENT)
        return Response(TipaxShipmentSerializer(shipment).data)

    @extend_schema(
        request=TipaxShipmentRequestSerializer,
        responses={200: TipaxShipmentSerializer},
    )
    def post(self, request, store_id, invoice_id):
        store = get_store_with_permission(
            request.user, store_id, SHIP_CODE
        )
        invoice = _get_invoice_or_404(store, invoice_id)
        serializer = TipaxShipmentRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        shipment = shipment_services.register_shipment(
            store=store,
            invoice=invoice,
            options=dict(serializer.validated_data),
            actor=request.user,
        )
        return Response(TipaxShipmentSerializer(shipment).data)