"""APIهای پنل ادمین پلتفرم برای بررسی و مدیریت فروشگاه‌ها."""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.checks import has_platform_permission
from apps.access.permissions import require_platform_permission

from . import admin_selectors, services
from .admin_serializers import (
    AdminStoreDetailSerializer,
    AdminStoreListSerializer,
    AdminStoreStatusSerializer,
)
from .exceptions import (
    InvalidStoreTransitionError,
    SellerNotActiveError,
    StoreReasonRequiredError,
)
from .models import Store, StoreStatus

VIEW_PERMISSION = "platform.sellers.store.view"
APPROVE_PERMISSION = "platform.sellers.store.approve"
SUSPEND_PERMISSION = "platform.sellers.store.suspend"


def _required_permission_for(current_status, target_status):
    """رد فروشگاه در انتظار = تصمیم بررسی (approve)؛ تعلیق و رفع تعلیق = suspend."""
    if target_status == StoreStatus.SUSPENDED:
        if current_status == StoreStatus.PENDING:
            return APPROVE_PERMISSION
        return SUSPEND_PERMISSION
    if current_status == StoreStatus.SUSPENDED:
        return SUSPEND_PERMISSION
    return APPROVE_PERMISSION


@extend_schema(
    parameters=[
        OpenApiParameter(
            name="status",
            type=str,
            enum=[choice[0] for choice in StoreStatus.choices],
            description="فیلتر روی وضعیت فروشگاه",
        )
    ]
)
class AdminStoreListView(generics.ListAPIView):
    """فهرست فروشگاه‌ها برای ادمین پلتفرم."""

    serializer_class = AdminStoreListSerializer

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Store.objects.none()
        require_platform_permission(self.request.user, VIEW_PERMISSION)
        return admin_selectors.list_stores_for_admin(
            status=self.request.query_params.get("status")
        )


class AdminStoreDetailView(APIView):
    """جزئیات فروشگاه همراه با اطلاعات فروشنده."""

    @extend_schema(responses={200: AdminStoreDetailSerializer})
    def get(self, request, store_id):
        require_platform_permission(request.user, VIEW_PERMISSION)
        store = admin_selectors.get_store_for_admin(store_id)
        if store is None:
            raise NotFound("فروشگاه پیدا نشد.")
        return Response(AdminStoreDetailSerializer(store).data)


class AdminStoreStatusView(APIView):
    """تغییر وضعیت فروشگاه: تأیید، رد، تعلیق یا رفع تعلیق."""

    @extend_schema(
        request=AdminStoreStatusSerializer,
        responses={200: AdminStoreDetailSerializer},
    )
    def post(self, request, store_id):
        if not (
            has_platform_permission(request.user, APPROVE_PERMISSION)
            or has_platform_permission(request.user, SUSPEND_PERMISSION)
        ):
            raise PermissionDenied("شما مجوز انجام این کار را ندارید.")

        serializer = AdminStoreStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        store = admin_selectors.get_store_for_admin(store_id)
        if store is None:
            raise NotFound("فروشگاه پیدا نشد.")

        target_status = serializer.validated_data["status"]
        require_platform_permission(
            request.user, _required_permission_for(store.status, target_status)
        )

        try:
            updated = services.change_store_status(
                store=store,
                new_status=target_status,
                reason=serializer.validated_data["reason"],
                actor=request.user,
            )
        except InvalidStoreTransitionError:
            raise ValidationError(
                {"status": ["این تغییر وضعیت در وضعیت فعلی فروشگاه مجاز نیست."]}
            )
        except StoreReasonRequiredError:
            raise ValidationError(
                {"reason": ["وارد کردن دلیل برای این تغییر وضعیت الزامی است."]}
            )
        except SellerNotActiveError:
            raise ValidationError(
                {"seller": ["ابتدا باید فروشنده این فروشگاه فعال شود."]}
            )

        updated = admin_selectors.get_store_for_admin(updated.pk)
        return Response(AdminStoreDetailSerializer(updated).data)