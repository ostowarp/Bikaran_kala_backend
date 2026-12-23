"""JSON API view of the online checkout."""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import cancelling, placing, services
from .serializers import (
    CancelledOrderSerializer,
    CheckoutPlaceInputSerializer,
    CheckoutPreviewInputSerializer,
    CheckoutPreviewSerializer,
    PlacedOrderSerializer,
)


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
        )
        result = {"lines": lines, "totals": totals}
        return Response(CheckoutPreviewSerializer(result).data)


class OnlineCheckoutPlaceView(APIView):
    """Pay for the cart of the signed-in buyer and save the order."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=CheckoutPlaceInputSerializer,
        responses={201: PlacedOrderSerializer},
    )
    def post(self, request):
        serializer = CheckoutPlaceInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        invoice, reference = placing.place_checkout(
            buyer=request.user,
            receiver=data["receiver"],
            rows=data["lines"],
            expected_total=data["expected_total"],
        )
        invoice.payment_reference = reference
        return Response(
            PlacedOrderSerializer(invoice).data,
            status=status.HTTP_201_CREATED,
        )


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
