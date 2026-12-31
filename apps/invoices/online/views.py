"""JSON API view of the online checkout."""
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import (
    get_store_with_permission,
    require_platform_permission,
)

from . import cancelling, idempotency, placing, services
from .serializers import (
    CancelledOrderSerializer,
    CheckoutPlaceInputSerializer,
    CheckoutPreviewInputSerializer,
    CheckoutPreviewSerializer,
    PlacedOrderSerializer,
)

VOID_CODE = "sales.sale.void"
CANCEL_CODE = "platform.orders.order.cancel"


class OnlineCheckoutPreviewView(APIView):
    """Price the cart of the signed-in buyer; nothing is saved."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=CheckoutPreviewInputSerializer,
        responses={200: CheckoutPreviewSerializer},
    )
    def post(self, request):
        serializer = CheckoutPreviewInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        lines, totals = services.preview_checkout(
            buyer=request.user,
            receiver=data["receiver"],
            rows=data["lines"],
            coupon_code=data.get("coupon_code"),
        )
        result = {"lines": lines, "totals": totals}
        return Response(CheckoutPreviewSerializer(result).data)


class OnlineCheckoutPlaceView(APIView):
    """Pay for the cart of the signed-in buyer and save the order."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=CheckoutPlaceInputSerializer,
        parameters=[
            OpenApiParameter(
                "Idempotency-Key",
                OpenApiTypes.STR,
                OpenApiParameter.HEADER,
                required=False,
            ),
        ],
        responses={201: PlacedOrderSerializer, 200: PlacedOrderSerializer},
    )
    def post(self, request):
        key = idempotency.clean_key(request.headers.get("Idempotency-Key"))
        serializer = CheckoutPlaceInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        args = {
            "buyer": request.user,
            "receiver": data["receiver"],
            "rows": data["lines"],
            "expected_total": data["expected_total"],
            "coupon_code": data.get("coupon_code"),
        }
        if key is None:
            invoice, reference = placing.place_checkout(**args)
            replayed = False
        else:
            invoice, reference, replayed = idempotency.place_once(
                key=key, **args
            )
        invoice.payment_reference = reference
        code = status.HTTP_200_OK if replayed else status.HTTP_201_CREATED
        response = Response(PlacedOrderSerializer(invoice).data, status=code)
        if replayed:
            response["Idempotent-Replay"] = "true"
        return response


class OnlineOrderCancelView(APIView):
    """The signed-in buyer cancels one of his own paid orders."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=None,
        responses={200: CancelledOrderSerializer},
    )
    def post(self, request, invoice_id):
        # Reading the body makes a body that is not JSON a 415.
        _ = request.data
        invoice, refunded = cancelling.cancel_order(
            buyer=request.user, invoice_id=invoice_id
        )
        invoice.refunded = refunded
        return Response(CancelledOrderSerializer(invoice).data)


class OnlineStoreOrderCancelView(APIView):
    """A seller cancels the paid order that has only his goods."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=None,
        responses={200: CancelledOrderSerializer},
    )
    def post(self, request, pk, invoice_id):
        # Reading the body makes a body that is not JSON a 415.
        _ = request.data
        store = get_store_with_permission(request.user, pk, VOID_CODE)
        invoice, refunded = cancelling.cancel_store_order(
            store=store, actor=request.user, invoice_id=invoice_id
        )
        invoice.refunded = refunded
        return Response(CancelledOrderSerializer(invoice).data)


class OnlinePlatformOrderCancelView(APIView):
    """A platform employee cancels any paid online order."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=None,
        responses={200: CancelledOrderSerializer},
    )
    def post(self, request, invoice_id):
        # Reading the body makes a body that is not JSON a 415.
        _ = request.data
        require_platform_permission(request.user, CANCEL_CODE)
        invoice, refunded = cancelling.cancel_platform_order(
            actor=request.user, invoice_id=invoice_id
        )
        invoice.refunded = refunded
        return Response(CancelledOrderSerializer(invoice).data)
