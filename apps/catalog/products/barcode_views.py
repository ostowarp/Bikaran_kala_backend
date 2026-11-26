from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import barcode_selectors, barcode_services, selectors, variant_selectors
from .barcode_input_serializers import (
    BarcodeCreateSerializer,
    VariantBarcodeSerializer,
)
from .views import UPDATE_PERMISSION, _detail_response


class ProductBarcodeCreateView(APIView):
    def post(self, request, product_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        product = selectors.get_product_for_admin(product_id)
        serializer = BarcodeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        barcode_services.add_barcode(
            actor=request.user,
            store=None,
            product=product,
            code=serializer.validated_data["code"],
        )
        return _detail_response(product.pk, status_code=status.HTTP_201_CREATED)


class BarcodeDetailView(APIView):
    def delete(self, request, barcode_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        barcode = barcode_selectors.get_barcode_for_admin(barcode_id)
        barcode_services.remove_barcode(
            actor=request.user, store=None, barcode=barcode
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class VariantBarcodeCreateView(APIView):
    def post(self, request, variant_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_admin(variant_id)
        serializer = VariantBarcodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "barcode" in data:
            barcode_services.link_barcode(
                actor=request.user,
                store=None,
                variant=variant,
                barcode=data["barcode"],
                is_primary=data["is_primary"],
            )
        else:
            barcode_services.add_barcode(
                actor=request.user,
                store=None,
                product=variant.product,
                code=data["code"],
                variant=variant,
                is_primary=data["is_primary"],
            )
        return _detail_response(
            variant.product_id, status_code=status.HTTP_201_CREATED
        )


class VariantBarcodeDetailView(APIView):
    def delete(self, request, variant_id, barcode_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_admin(variant_id)
        barcode = barcode_selectors.get_barcode_for_admin(barcode_id)
        barcode_services.unlink_barcode(
            actor=request.user, store=None, variant=variant, barcode=barcode
        )
        return Response(status=status.HTTP_204_NO_CONTENT)