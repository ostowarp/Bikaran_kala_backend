"""JSON API views of the sale invoices of a store."""
from decimal import Decimal, InvalidOperation

from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_store_permission
from apps.access.permissions import get_store_with_permission
from apps.inventory.stock.view_helpers import paginate, read_query
from apps.invoices import rules

from . import selectors, services
from .serializers import (
    SaleInvoiceCreateSerializer,
    SaleInvoiceListSerializer,
    SaleInvoiceQuerySerializer,
    SaleInvoiceSerializer,
)

VIEW_CODE = "sales.sale.view"
CREATE_CODE = "sales.sale.create"
DISCOUNT_CODE = "sales.sale.discount.apply"
DISCOUNT_DENIED = "برای ثبت تخفیف مجوز ندارید."
NO_LIMIT = Decimal("Infinity")


def _get_invoice_or_404(store, invoice_id):
    invoice = selectors.get_invoice(store, invoice_id)
    if invoice is None:
        raise NotFound("فاکتور پیدا نشد.")
    return invoice


def _is_discount(raw):
    """True only for a valid discount above zero; bad values are not."""
    try:
        value = rules.clean_discount_amount(raw, max_allowed=NO_LIMIT)
    except (rules.InvoiceRuleError, InvalidOperation):
        return False
    return value > 0


def _has_discount(lines):
    return any(
        _is_discount(line.get("discount_amount", 0)) for line in lines
    )


class SaleInvoiceListCreateView(APIView):
    parser_classes = [JSONParser]

    @extend_schema(
        parameters=[SaleInvoiceQuerySerializer],
        responses={200: SaleInvoiceListSerializer(many=True)},
    )
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, VIEW_CODE)
        query = read_query(SaleInvoiceQuerySerializer, request)
        rows = selectors.list_invoices(
            store,
            party_id=query.get("party_id"),
            number=query.get("number"),
            status=query.get("status"),
            issued_from=query.get("issued_from"),
            issued_to=query.get("issued_to"),
            search=query.get("search"),
        )
        return paginate(request, rows, SaleInvoiceListSerializer)

    @extend_schema(
        request=SaleInvoiceCreateSerializer,
        responses={201: SaleInvoiceSerializer},
    )
    def post(self, request, pk):
        store = get_store_with_permission(request.user, pk, CREATE_CODE)
        serializer = SaleInvoiceCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if _has_discount(data["lines"]) and not has_store_permission(
            request.user, store, DISCOUNT_CODE
        ):
            raise PermissionDenied(DISCOUNT_DENIED)
        invoice = services.create_sale_invoice(
            actor=request.user, store=store, data=data
        )
        return Response(
            SaleInvoiceSerializer(invoice).data,
            status=status.HTTP_201_CREATED,
        )


class SaleInvoiceDetailView(APIView):
    parser_classes = [JSONParser]

    @extend_schema(responses={200: SaleInvoiceSerializer})
    def get(self, request, pk, invoice_id):
        store = get_store_with_permission(request.user, pk, VIEW_CODE)
        invoice = _get_invoice_or_404(store, invoice_id)
        return Response(SaleInvoiceSerializer(invoice).data)