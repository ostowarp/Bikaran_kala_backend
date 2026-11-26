from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import barcode_selectors, barcode_services, selectors, variant_selectors
from .barcode_input_serializers import (
    BarcodeCreateSerializer,
    VariantBarcodeSerializer,
)
from .seller_variant_views import _product_response
from .seller_views import UPDATE_PERMISSION, _store_for


class StoreProductBarcodeCreateView(APIView):
    """POST: افزودن بارکد به کالای پیش‌نویس یا ردشدهٔ همین فروشگاه."""

    def post(self, request, store_id, product_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        product = selectors.get_product_for_store(store, product_id)
        serializer = BarcodeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        barcode_services.add_barcode(
            actor=request.user,
            store=store,
            product=product,
            code=serializer.validated_data["code"],
        )
        return _product_response(
            request, store, product_id, status_code=status.HTTP_201_CREATED
        )


class StoreBarcodeDetailView(APIView):
    """DELETE: حذف کامل یک بارکد کالا."""

    def delete(self, request, store_id, barcode_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        barcode = barcode_selectors.get_barcode_for_store(store, barcode_id)
        barcode_services.remove_barcode(
            actor=request.user, store=store, barcode=barcode
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class StoreVariantBarcodeCreateView(APIView):
    """POST: بارکد جدید (code) یا بارکد موجود کالا (barcode_id) برای واریانت."""

    def post(self, request, store_id, variant_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_store(store, variant_id)
        serializer = VariantBarcodeSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        if "barcode" in data:
            barcode_services.link_barcode(
                actor=request.user,
                store=store,
                variant=variant,
                barcode=data["barcode"],
                is_primary=data["is_primary"],
            )
        else:
            barcode_services.add_barcode(
                actor=request.user,
                store=store,
                product=variant.product,
                code=data["code"],
                variant=variant,
                is_primary=data["is_primary"],
            )
        return _product_response(
            request, store, variant.product_id, status_code=status.HTTP_201_CREATED
        )


class StoreVariantBarcodeDetailView(APIView):
    """DELETE: جدا کردن بارکد از واریانت (خود بارکد روی کالا می‌ماند)."""

    def delete(self, request, store_id, variant_id, barcode_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        variant = variant_selectors.get_variant_for_store(store, variant_id)
        barcode = barcode_selectors.get_barcode_for_store(store, barcode_id)
        barcode_services.unlink_barcode(
            actor=request.user, store=store, variant=variant, barcode=barcode
        )
        return Response(status=status.HTTP_204_NO_CONTENT)