"""JSON API to check a pending Tipax shipment of an online invoice."""

from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.invoices.selectors import get_store_online_invoice

from . import shipment_refresh
from .shipment_serializers import TipaxShipmentSerializer
from .shipment_views import MSG_NO_INVOICE, SHIP_CODE

MSG_BODY_NOT_EMPTY = "بدنه درخواست باید خالی باشد."


class TipaxShipmentRefreshView(APIView):
    """Ask Tipax about the pending shipment of this store."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=None,
        responses={200: TipaxShipmentSerializer},
    )
    def post(self, request, store_id, invoice_id):
        store = get_store_with_permission(
            request.user, store_id, SHIP_CODE
        )
        invoice = get_store_online_invoice(store, invoice_id)
        if invoice is None:
            raise NotFound(MSG_NO_INVOICE)
        if request.data:
            raise ValidationError(MSG_BODY_NOT_EMPTY)
        shipment = shipment_refresh.refresh_shipment(
            store=store,
            invoice=invoice,
            actor=request.user,
        )
        return Response(TipaxShipmentSerializer(shipment).data)
# END_OF_FILE