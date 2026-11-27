from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import image_selectors, image_services, selectors, variant_selectors
from .image_input_serializers import ImageUploadSerializer
from .seller_views import UPDATE_PERMISSION, _store_for
from .serializers import ProductImageSerializer


class StoreProductImageCreateView(APIView):
    """POST (multipart): افزودن عکس به کالای پیش‌نویس یا ردشدهٔ همین فروشگاه."""

    def post(self, request, store_id, product_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        product = selectors.get_product_for_store(store, product_id)
        serializer = ImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        variant = None
        variant_id = serializer.validated_data["variant_id"]
        if variant_id is not None:
            variant = variant_selectors.get_variant_for_store(store, variant_id)
        created = image_services.add_image(
            actor=request.user,
            store=store,
            product=product,
            image=serializer.validated_data["image"],
            variant=variant,
        )
        image = image_selectors.get_image_for_store(store, created.pk)
        return Response(
            ProductImageSerializer(image).data, status=status.HTTP_201_CREATED
        )


class StoreProductImageDetailView(APIView):
    """DELETE: حذف عکس."""

    def delete(self, request, store_id, image_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        image = image_selectors.get_image_for_store(store, image_id)
        image_services.delete_image(actor=request.user, store=store, image=image)
        return Response(status=status.HTTP_204_NO_CONTENT)


class StoreProductImageSetMainView(APIView):
    """POST: این عکس را عکس اصلی کالا می‌کند."""

    def post(self, request, store_id, image_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        image = image_selectors.get_image_for_store(store, image_id)
        image_services.set_main_image(actor=request.user, store=store, image=image)
        image = image_selectors.get_image_for_store(store, image_id)
        return Response(ProductImageSerializer(image).data)