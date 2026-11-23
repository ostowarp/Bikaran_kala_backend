from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission
from apps.pricing.taxes import selectors as tax_selectors
from apps.pricing.store_settings import services
from apps.pricing.store_settings.selectors import get_pricing_settings
from apps.pricing.store_settings.serializers import (
    PricingSettingsSerializer,
    PricingSettingsUpdateSerializer,
)


SETTINGS_VIEW = "pricing.settings.view"
SETTINGS_UPDATE = "pricing.settings.update"


class StorePricingSettingsView(APIView):
    def get(self, request, store_id):
        store = get_store_with_permission(request.user, store_id, SETTINGS_VIEW)
        settings = get_pricing_settings(store)
        return Response(PricingSettingsSerializer(settings).data)

    def patch(self, request, store_id):
        store = get_store_with_permission(request.user, store_id, SETTINGS_UPDATE)

        serializer = PricingSettingsUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)

        default_tax_class_id = changes.get("default_tax_class", ...)
        if default_tax_class_id is not ...:
            if default_tax_class_id is None:
                changes["default_tax_class"] = None
            else:
                changes["default_tax_class"] = tax_selectors.get_store_tax_class(
                    store, default_tax_class_id
                )

        settings = services.update_pricing_settings(
            actor=request.user,
            store=store,
            **changes,
        )
        return Response(
            PricingSettingsSerializer(settings).data,
            status=status.HTTP_200_OK,
        )