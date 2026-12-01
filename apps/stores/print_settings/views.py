from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import PermissionDenied
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_store_permission
from apps.access.permissions import (
    get_store_for_member,
    get_store_with_permission,
)

from . import selectors, services
from .serializers import PrintSettingsInputSerializer

READ_CODES = ("store.settings.view", "sales.invoice.print")
WRITE_CODE = "store.settings.update"


class StorePrintSettingsView(APIView):
    """تنظیمات چاپ فاکتور و رسید فروشگاه: دیدن و جایگزینی کامل."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: PrintSettingsInputSerializer})
    def get(self, request, pk):
        store = get_store_for_member(request.user, pk)
        allowed = any(
            has_store_permission(request.user, store, code)
            for code in READ_CODES
        )
        if not allowed:
            raise PermissionDenied("شما مجوز انجام این کار را ندارید.")
        return Response(selectors.get_print_settings(store))

    @extend_schema(
        request=PrintSettingsInputSerializer,
        responses={200: PrintSettingsInputSerializer},
    )
    def put(self, request, pk):
        store = get_store_with_permission(request.user, pk, WRITE_CODE)
        serializer = PrintSettingsInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        config = services.update_print_settings(
            actor=request.user,
            store=store,
            config=serializer.validated_data,
        )
        return Response(config)