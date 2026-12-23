"""JSON API view of the online checkout."""
from drf_spectacular.utils import extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from . import services
from .serializers import (
    CheckoutPreviewInputSerializer,
    CheckoutPreviewSerializer,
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