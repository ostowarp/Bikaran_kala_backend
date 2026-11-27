from django.db.models import prefetch_related_objects
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import selectors, variant_selectors, variant_services
from .serializers import VariantSerializer
from .variant_input_serializers import (
    VariantCreateSerializer,
    VariantOptionsSerializer,
    VariantUpdateSerializer,
)
from .views import UPDATE_PERMISSION, _detail_response


def _variant_response(variant_id, *, status_code=status.HTTP_200_OK):
    """واریانت را تازه از دیتابیس می‌خواند تا مقدارهای ذخیره‌شده در پاسخ باشند."""
    variant = variant_selectors.get_variant_for_admin(variant_id)
    prefetch_related_objects(
        [variant],
        "option_values__attribute",
        "option_values__option",
        "variant_barcodes__barcode",
    )
    return Response(VariantSerializer(variant).data, status=status_code)


class VariantCreateView(APIView):
    def post(self, request, product_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        product = selectors.get_product_for_admin(product_id)
        serializer = VariantCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        variant = variant_services.create_variant(
            actor=request.user,
            store=None,
            product=product,
            name=data["name"],
            option_values=data["options"],
            weight_grams=data["weight_grams"],
            length_mm=data["length_mm"],
            width_mm=data["width_mm"],
            height_mm=data["height_mm"],
        )
        return _variant_response(variant.pk, status_code=status.HTTP_201_CREATED)


class VariantDetailView(APIView):
    def patch(self, request, variant_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_admin(variant_id)
        serializer = VariantUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        variant_services.update_variant(
            actor=request.user,
            store=None,
            variant=variant,
            **serializer.validated_data,
        )
        return _variant_response(variant.pk)


class VariantOptionsView(APIView):
    def put(self, request, variant_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_admin(variant_id)
        serializer = VariantOptionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        variant_services.set_variant_options(
            actor=request.user,
            store=None,
            variant=variant,
            option_values=serializer.validated_data["options"],
        )
        return _variant_response(variant.pk)


class VariantSetDefaultView(APIView):
    def post(self, request, variant_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_admin(variant_id)
        variant_services.set_default_variant(
            actor=request.user, store=None, variant=variant
        )
        return _detail_response(variant.product_id)