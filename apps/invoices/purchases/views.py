"""JSON API views of the purchase invoices of a store."""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.inventory.stock.view_helpers import paginate, read_query
from apps.invoices import services as invoice_services

from . import selectors, services
from .serializers import (
    EmptyBodySerializer,
    PurchaseInvoiceCreateSerializer,
    PurchaseInvoiceListSerializer,
    PurchaseInvoiceQuerySerializer,
    PurchaseInvoiceSerializer,
)

VIEW_CODE = "purchases.purchase.view"
CREATE_CODE = "purchases.purchase.create"
RECEIVE_CODE = "purchases.purchase.receive"


def _get_invoice_or_404(store, invoice_id):
    invoice = selectors.get_invoice(store, invoice_id)
    if invoice is None:
        raise NotFound("فاکتور پیدا نشد.")
    return invoice


class PurchaseInvoiceListCreateView(APIView):
    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[PurchaseInvoiceQuerySerializer],
        responses={200: PurchaseInvoiceListSerializer(many=True)},
    )
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, VIEW_CODE)
        query = read_query(PurchaseInvoiceQuerySerializer, request)
        rows = selectors.list_invoices(
            store,
            party_id=query.get("party_id"),
            number=query.get("number"),
            status=query.get("status"),
            issued_from=query.get("issued_from"),
            issued_to=query.get("issued_to"),
            search=query.get("search"),
        )
        return paginate(request, rows, PurchaseInvoiceListSerializer)

    @extend_schema(
        request=PurchaseInvoiceCreateSerializer,
        responses={201: PurchaseInvoiceSerializer},
    )
    def post(self, request, pk):
        store = get_store_with_permission(request.user, pk, CREATE_CODE)
        serializer = PurchaseInvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invoice = services.create_purchase_invoice(
            actor=request.user,
            store=store,
            data=serializer.validated_data,
        )
        return Response(
            PurchaseInvoiceSerializer(invoice).data,
            status=status.HTTP_201_CREATED,
        )


class PurchaseInvoiceDetailView(APIView):
    parser_classes = [JSONParser]

    @extend_schema(responses={200: PurchaseInvoiceSerializer})
    def get(self, request, pk, invoice_id):
        store = get_store_with_permission(request.user, pk, VIEW_CODE)
        invoice = _get_invoice_or_404(store, invoice_id)
        return Response(PurchaseInvoiceSerializer(invoice).data)


class PurchaseInvoiceReceiveView(APIView):
    parser_classes = [JSONParser]

    @extend_schema(request=None, responses={200: PurchaseInvoiceSerializer})
    def post(self, request, pk, invoice_id):
        store = get_store_with_permission(request.user, pk, RECEIVE_CODE)
        invoice = _get_invoice_or_404(store, invoice_id)
        EmptyBodySerializer(data=request.data).is_valid(raise_exception=True)
        invoice_services.receive_purchase(
            actor=request.user, invoice=invoice
        )
        invoice = _get_invoice_or_404(store, invoice_id)
        return Response(PurchaseInvoiceSerializer(invoice).data)