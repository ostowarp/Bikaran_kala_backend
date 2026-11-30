import mimetypes

from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_platform_permission
from apps.access.permissions import require_platform_permission
from apps.sellers.models import SellerDocumentStatus
from apps.sellers.platform_admin import selectors as seller_selectors

from . import selectors, services
from .admin_serializers import (
    AdminSellerDocumentReviewSerializer,
    AdminSellerDocumentSerializer,
)

DOCUMENT_VIEW_PERMISSION = "platform.sellers.document.view"
APPROVE_PERMISSION = "platform.sellers.seller.approve"
REJECT_PERMISSION = "platform.sellers.seller.reject"


def _get_document_or_404(seller_id, document_id):
    document = selectors.get_document_for_admin(seller_id, document_id)
    if document is None:
        raise NotFound("مدرک پیدا نشد.")
    return document


class AdminSellerDocumentListView(APIView):
    """فهرست مدارک یک فروشنده برای مدیر پلتفرم."""

    @extend_schema(responses={200: AdminSellerDocumentSerializer(many=True)})
    def get(self, request, seller_id):
        require_platform_permission(request.user, DOCUMENT_VIEW_PERMISSION)
        if seller_selectors.get_seller_by_id(seller_id) is None:
            raise NotFound("فروشنده پیدا نشد.")
        documents = selectors.list_documents_for_admin(seller_id)
        return Response(AdminSellerDocumentSerializer(documents, many=True).data)


class AdminSellerDocumentDetailView(APIView):
    """حذف مدرک توسط مدیر؛ مدرک تأییدشده هم حذف می‌شود."""

    @extend_schema(responses={204: None})
    def delete(self, request, seller_id, document_id):
        require_platform_permission(request.user, REJECT_PERMISSION)
        document = _get_document_or_404(seller_id, document_id)
        services.delete_document(
            actor=request.user, document=document, by_admin=True
        )
        return Response(status=status.HTTP_204_NO_CONTENT)


class AdminSellerDocumentFileView(APIView):
    """دانلود فایل مدرک؛ آدرس عمومی ندارد."""

    @extend_schema(responses={(200, "*/*"): OpenApiTypes.BINARY})
    def get(self, request, seller_id, document_id):
        require_platform_permission(request.user, DOCUMENT_VIEW_PERMISSION)
        document = _get_document_or_404(seller_id, document_id)
        content_type = (
            mimetypes.guess_type(document.file.name)[0] or "application/octet-stream"
        )
        response = FileResponse(document.file.open("rb"), content_type=content_type)
        response["Cache-Control"] = "private, no-store"
        return response


class AdminSellerDocumentReviewView(APIView):
    """تأیید یا رد مدرک؛ بررسی دوباره در هر وضعیت آزاد است."""

    @extend_schema(
        request=AdminSellerDocumentReviewSerializer,
        responses={200: AdminSellerDocumentSerializer},
    )
    def post(self, request, seller_id, document_id):
        if not (
            has_platform_permission(request.user, APPROVE_PERMISSION)
            or has_platform_permission(request.user, REJECT_PERMISSION)
        ):
            raise PermissionDenied("شما مجوز انجام این کار را ندارید.")
        serializer = AdminSellerDocumentReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        document = _get_document_or_404(seller_id, document_id)
        target = serializer.validated_data["status"]
        if target == SellerDocumentStatus.APPROVED:
            require_platform_permission(request.user, APPROVE_PERMISSION)
        else:
            require_platform_permission(request.user, REJECT_PERMISSION)
        updated = services.review_document(
            actor=request.user,
            document=document,
            status=target,
            reason=serializer.validated_data["reason"],
        )
        return Response(AdminSellerDocumentSerializer(updated).data)