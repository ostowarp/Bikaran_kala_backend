from rest_framework import status
from rest_framework.views import APIView

from . import selectors, variant_selectors, variant_services
from .seller_views import UPDATE_PERMISSION, _detail_response, _store_for
from .variant_input_serializers import (
    VariantCreateSerializer,
    VariantOptionsSerializer,
    VariantUpdateSerializer,
)


def _product_response(request, store, product_id, *, status_code=status.HTTP_200_OK):
    """کالا را تازه از دیتابیس می‌خواند و جزئیاتش را برمی‌گرداند."""
    product = selectors.get_product_for_store(store, product_id)
    return _detail_response(request, store, product, status_code=status_code)


class StoreVariantCreateView(APIView):
    """POST: افزودن واریانت به کالای پیش‌نویس یا ردشدهٔ همین فروشگاه."""

    def post(self, request, store_id, product_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        product = selectors.get_product_for_store(store, product_id)
        serializer = VariantCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        variant_services.create_variant(
            actor=request.user,
            store=store,
            product=product,
            name=data["name"],
            option_values=data["options"],
            weight_grams=data["weight_grams"],
            length_mm=data["length_mm"],
            width_mm=data["width_mm"],
            height_mm=data["height_mm"],
        )
        return _product_response(
            request, store, product_id, status_code=status.HTTP_201_CREATED
        )


class StoreVariantDetailView(APIView):
    """PATCH: ویرایش نام یا فعال بودن واریانت."""

    def patch(self, request, store_id, variant_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_store(store, variant_id)
        serializer = VariantUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        variant_services.update_variant(
            actor=request.user,
            store=store,
            variant=variant,
            **serializer.validated_data,
        )
        return _product_response(request, store, variant.product_id)


class StoreVariantOptionsView(APIView):
    """PUT: جایگزینی کامل گزینه‌های تنوع واریانت."""

    def put(self, request, store_id, variant_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_store(store, variant_id)
        serializer = VariantOptionsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        variant_services.set_variant_options(
            actor=request.user,
            store=store,
            variant=variant,
            option_values=serializer.validated_data["options"],
        )
        return _product_response(request, store, variant.product_id)


class StoreVariantSetDefaultView(APIView):
    """POST: تعیین واریانت پیش‌فرض کالا."""

    def post(self, request, store_id, variant_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_store(store, variant_id)
        variant_services.set_default_variant(
            actor=request.user, store=store, variant=variant
        )
        return _product_response(request, store, variant.product_id)