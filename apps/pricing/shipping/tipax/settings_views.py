"""Platform admin API for the Tipax settings and the locations sync."""

from drf_spectacular.utils import extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import settings_selectors, settings_services
from .locations_services import sync_tipax_locations
from .settings_serializers import (
    TipaxSettingsSerializer,
    TipaxSettingsUpdateSerializer,
    TipaxSyncRequestSerializer,
    TipaxSyncResultSerializer,
)

VIEW_PERMISSION = "platform.settings.setting.view"
MANAGE_PERMISSION = "platform.settings.shipping.manage"


class TipaxSettingsView(APIView):
    """Read or replace the Tipax connection settings."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: TipaxSettingsSerializer})
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        data = settings_selectors.get_tipax_settings()
        return Response(TipaxSettingsSerializer(data).data)

    @extend_schema(
        request=TipaxSettingsUpdateSerializer,
        responses={200: TipaxSettingsSerializer},
    )
    def put(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        serializer = TipaxSettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = settings_services.update_tipax_settings(
            actor=request.user, **serializer.validated_data
        )
        return Response(TipaxSettingsSerializer(data).data)


class TipaxSyncView(APIView):
    """Copy the Tipax states and cities into our cache now."""

    parser_classes = [JSONParser]

    @extend_schema(
        request=TipaxSyncRequestSerializer,
        responses={200: TipaxSyncResultSerializer},
    )
    def post(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        serializer = TipaxSyncRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = sync_tipax_locations(actor=request.user)
        return Response(TipaxSyncResultSerializer(result).data)