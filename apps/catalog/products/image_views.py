from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission

from . import image_selectors, image_services, selectors, variant_selectors
from .image_input_serializers import ImageUploadSerializer
from .serializers import ProductImageSerializer
from .views import UPDATE_PERMISSION


class ProductImageCreateView(APIView):
    """POST (multipart): افزودن عکس به کالا؛ فیلدها: image، variant_id (اختیاری)."""

    def post(self, request, product_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        product = selectors.get_product_for_admin(product_id)
        serializer = ImageUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        variant = None
        variant_id = serializer.validated_data["variant_id"]
        if variant_id is not None:
            variant = variant_selectors.get_variant_for_admin(variant_id)
        created = image_services.add_image(
            actor=request.user,
            store=None,
            product=product,
            image=serializer.validated_data["image"],
            variant=variant,
        )
        image = image_selectors.get_image_for_admin(created.pk)
        return Response(
            ProductImageSerializer(image).data, status=status.HTTP_201_CREATED
        )


class ProductImageDetailView(APIView):
    """DELETE: حذف عکس."""

    def delete(self, request, image_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        image = image_selectors.get_image_for_admin(image_id)
        image_services.delete_image(actor=request.user, store=None, image=image)
        return Response(status=status.HTTP_204_NO_CONTENT)


class ProductImageSetMainView(APIView):
    """POST: این عکس را عکس اصلی کالا می‌کند."""

    def post(self, request, image_id):
        require_platform_permission(request.user, UPDATE_PERMISSION)
        image = image_selectors.get_image_for_admin(image_id)
        image_services.set_main_image(actor=request.user, store=None, image=image)
        image = image_selectors.get_image_for_admin(image_id)
        return Response(ProductImageSerializer(image).data)