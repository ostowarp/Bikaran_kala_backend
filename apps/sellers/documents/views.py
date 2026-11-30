import mimetypes

from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.sellers.profile import selectors as profile_selectors

from . import selectors, services
from .serializers import (
    SellerDocumentReplaceSerializer,
    SellerDocumentSerializer,
    SellerDocumentUploadSerializer,
)


def _get_own_seller_or_404(user):
    seller = profile_selectors.get_seller_by_owner(user)
    if seller is None:
        raise NotFound("شما هنوز به‌عنوان فروشنده ثبت‌نام نکرده‌اید.")
    return seller


def _get_own_document_or_404(user, document_id):
    seller = _get_own_seller_or_404(user)
    document = selectors.get_seller_document(seller, document_id)
    if document is None:
        raise NotFound("مدرک پیدا نشد.")
    return document


class SellerDocumentListCreateView(APIView):
    """فهرست مدارک فروشنده و آپلود مدرک تازه."""

    @extend_schema(responses={200: SellerDocumentSerializer(many=True)})
    def get(self, request):
        seller = _get_own_seller_or_404(request.user)
        documents = selectors.list_seller_documents(seller)
        return Response(SellerDocumentSerializer(documents, many=True).data)

    @extend_schema(
        request=SellerDocumentUploadSerializer,
        responses={201: SellerDocumentSerializer},
    )
    def post(self, request):
        seller = _get_own_seller_or_404(request.user)
        serializer = SellerDocumentUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = services.upload_document(
            actor=request.user, seller=seller, **serializer.validated_data
        )
        return Response(
            SellerDocumentSerializer(document).data, status=status.HTTP_201_CREATED
        )


class SellerDocumentDetailView(APIView):
    """جایگزینی فایل مدرک و حذف مدرک."""

    @extend_schema(
        request=SellerDocumentReplaceSerializer,
        responses={200: SellerDocumentSerializer},
    )
    def put(self, request, document_id):
        document = _get_own_document_or_404(request.user, document_id)
        serializer = SellerDocumentReplaceSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = services.replace_document(
            actor=request.user, document=document, **serializer.validated_data
        )
        return Response(SellerDocumentSerializer(document).data)

    @extend_schema(responses={204: None})
    def delete(self, request, document_id):
        document = _get_own_document_or_404(request.user, document_id)
        services.delete_document(actor=request.user, document=document)
        return Response(status=status.HTTP_204_NO_CONTENT)


class SellerDocumentFileView(APIView):
    """دانلود فایل مدرک خود فروشنده؛ آدرس عمومی ندارد."""

    @extend_schema(responses={(200, "*/*"): OpenApiTypes.BINARY})
    def get(self, request, document_id):
        document = _get_own_document_or_404(request.user, document_id)
        content_type = (
            mimetypes.guess_type(document.file.name)[0] or "application/octet-stream"
        )
        response = FileResponse(document.file.open("rb"), content_type=content_type)
        response["Cache-Control"] = "private, no-store"
        return response