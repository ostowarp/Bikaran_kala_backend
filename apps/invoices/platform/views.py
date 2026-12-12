"""Platform identity and print settings of online invoices."""
from drf_spectacular.utils import extend_schema
from rest_framework.parsers import JSONParser
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import selectors, services
from .serializers import (
    PlatformPrintSettingsInputSerializer,
    PlatformPrintSettingsSerializer,
    PlatformProfileInputSerializer,
    PlatformProfileSerializer,
)

VIEW_CODE = "platform.settings.setting.view"
UPDATE_CODE = "platform.settings.setting.update"


class PlatformProfileView(APIView):
    """Identity of the platform on online invoices: see and replace."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: PlatformProfileSerializer})
    def get(self, request):
        require_platform_permission(request.user, VIEW_CODE)
        return Response(selectors.get_platform_profile())

    @extend_schema(
        request=PlatformProfileInputSerializer,
        responses={200: PlatformProfileSerializer},
    )
    def put(self, request):
        require_platform_permission(request.user, UPDATE_CODE)
        serializer = PlatformProfileInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        profile = services.update_platform_profile(
            actor=request.user, data=serializer.validated_data
        )
        return Response(profile)


class PlatformPrintSettingsView(APIView):
    """Print settings of online invoices: see and replace."""

    parser_classes = [JSONParser]

    @extend_schema(responses={200: PlatformPrintSettingsSerializer})
    def get(self, request):
        require_platform_permission(request.user, VIEW_CODE)
        return Response(selectors.get_platform_print_config())

    @extend_schema(
        request=PlatformPrintSettingsInputSerializer,
        responses={200: PlatformPrintSettingsSerializer},
    )
    def put(self, request):
        require_platform_permission(request.user, UPDATE_CODE)
        serializer = PlatformPrintSettingsInputSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        config = services.update_platform_print_config(
            actor=request.user, config=serializer.validated_data
        )
        return Response(config)