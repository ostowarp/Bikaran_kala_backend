"""APIهای پنل ادمین پلتفرم برای بررسی و مدیریت فروشندگان."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_platform_permission
from apps.access.permissions import require_platform_permission

from . import selectors, services
from apps.sellers.exceptions import InvalidSellerTransitionError, ReasonRequiredError
from apps.sellers.models import Seller, SellerStatus
from .serializers import (
    AdminSellerDetailSerializer,
    AdminSellerListSerializer,
    AdminSellerStatusSerializer,
)

VIEW_PERMISSION = "platform.sellers.seller.view"
APPROVE_PERMISSION = "platform.sellers.seller.approve"
SUSPEND_PERMISSION = "platform.sellers.seller.suspend"


def _required_permission_for(current_status, target_status):
    """تعلیق و رفع تعلیق مجوز suspend می‌خواهد؛ بقیه مجوز approve."""
    if target_status == SellerStatus.SUSPENDED:
        return SUSPEND_PERMISSION
    if current_status == SellerStatus.SUSPENDED and target_status == SellerStatus.ACTIVE:
        return SUSPEND_PERMISSION
    return APPROVE_PERMISSION


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="status",
            type=str,
            enum=[choice[0] for choice in SellerStatus.choices],
            description="فیلتر روی وضعیت فروشنده",
        )
    ]
)
class AdminSellerListView(generics.ListAPIView):
    """فهرست فروشندگان برای ادمین پلتفرم."""

    serializer_class = AdminSellerListSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Seller.objects.none()
        require_platform_permission(self.request.user, VIEW_PERMISSION)
        return selectors.list_sellers_for_admin(
            status=self.request.query_params.get("status")
        )


class AdminSellerDetailView(APIView):
    """جزئیات فروشنده همراه با اطلاعات حقوقی برای بررسی."""

    @extend_schema(responses={200: AdminSellerDetailSerializer})
    def get(self, request, seller_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        seller = selectors.get_seller_by_id(seller_id)
        if seller is None:
            raise NotFound("فروشنده پیدا نشد.")
        return Response(AdminSellerDetailSerializer(seller).data)


class AdminSellerStatusView(APIView):
    """تغییر وضعیت فروشنده: تأیید، رد، فعال‌سازی مستقیم، تعلیق یا رفع تعلیق."""

    @extend_schema(
        request=AdminSellerStatusSerializer,
        responses={200: AdminSellerDetailSerializer},
    )
    def post(self, request, seller_id):
        # قبل از خواندن دیتابیس چک می‌کنیم کاربر اصلاً دسترسی تغییردادن دارد یا نه
        if not (
            has_platform_permission(request.user, APPROVE_PERMISSION)
            or has_platform_permission(request.user, SUSPEND_PERMISSION)
        ):
            raise PermissionDenied("شما مجوز انجام این کار را ندارید.")

        serializer = AdminSellerStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        seller = selectors.get_seller_by_id(seller_id)
        if seller is None:
            raise NotFound("فروشنده پیدا نشد.")

        target_status = serializer.validated_data["status"]
        required = _required_permission_for(seller.status, target_status)
        require_platform_permission(request.user, required)

        try:
            updated = services.change_seller_status(
                seller=seller,
                new_status=target_status,
                reason=serializer.validated_data["reason"],
                actor=request.user,
            )
        except InvalidSellerTransitionError:
            raise ValidationError(
                {"status": ["این تغییر وضعیت در وضعیت فعلی فروشنده مجاز نیست."]}
            )
        except ReasonRequiredError:
            raise ValidationError(
                {"reason": ["وارد کردن دلیل برای این تغییر وضعیت الزامی است."]}
            )

        return Response(AdminSellerDetailSerializer(updated).data)