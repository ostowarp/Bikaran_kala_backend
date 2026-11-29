import mimetypes

from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission

from . import services
from .serializers import StoreStampSerializer, StoreStampUploadSerializer


class StoreStampView(APIView):
    """مهر فروشگاه: دیدن، گذاشتن و برداشتن. مهر آدرس عمومی ندارد."""

    @extend_schema(responses={(200, "image/*"): OpenApiTypes.BINARY})
    def get(self, request, pk):
        store = get_store_with_permission(request.user, pk, "store.settings.view")
        if not store.stamp:
            raise NotFound("مهر فروشگاه ثبت نشده است.")
        content_type = (
            mimetypes.guess_type(store.stamp.name)[0] or "application/octet-stream"
        )
        response = FileResponse(store.stamp.open("rb"), content_type=content_type)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(
        request=StoreStampUploadSerializer, responses={200: StoreStampSerializer}
    )
    def put(self, request, pk):
        store = get_store_with_permission(request.user, pk, "store.settings.update")
        serializer = StoreStampUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        services.update_stamp(
            actor=request.user, store=store, stamp=serializer.validated_data["stamp"]
        )
        return Response({"has_stamp": True})

    @extend_schema(responses={200: StoreStampSerializer})
    def delete(self, request, pk):
        store = get_store_with_permission(request.user, pk, "store.settings.update")
        if not store.stamp:
            raise NotFound("مهر فروشگاه ثبت نشده است.")
        services.remove_stamp(actor=request.user, store=store)
        return Response({"has_stamp": False})
