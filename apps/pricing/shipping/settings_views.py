"""Platform admin API for the shipping settings."""

from drf_spectacular.utils import extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import settings_selectors, settings_services
from .settings_serializers import (
    ShippingSettingsSerializer,
    ShippingSettingsUpdateSerializer,
)
from .views import MANAGE_PERMISSION, VIEW_PERMISSION


class ShippingSettingsView(APIView):
    """Read or replace the default amount and the free threshold."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: ShippingSettingsSerializer})
    def get(self, request):
        require_platform_permission(request.user, VIEW_PERMISSION)
        data = settings_selectors.get_shipping_settings()
        return Response(ShippingSettingsSerializer(data).data)

    @extend_schema(
        request=ShippingSettingsUpdateSerializer,
        responses={200: ShippingSettingsSerializer},
    )
    def put(self, request):
        require_platform_permission(request.user, MANAGE_PERMISSION)
        serializer = ShippingSettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = settings_services.update_shipping_settings(
            actor=request.user, **serializer.validated_data
        )
        return Response(ShippingSettingsSerializer(data).data)