"""
Viewهای قبول دعوت‌نامه (سمت کارمند):
- پیش‌نمایش دعوت (بدون ورود و بدون مصرف کردن)
- کاربر واردشده: accept
- کاربر بدون حساب: accept-new (بدون نیاز به ورود، با ورود خودکار)

همه throttle دارند تا کسی نتواند پشت سر هم کد یا رمز امتحان کند.
"""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView

from apps.accounts import services as account_services
from apps.accounts.serializers import UserSerializer
from apps.core.base_views import PublicAPIView

from . import services
from .serializers import (
    AcceptInvitationSerializer,
    AcceptNewUserSerializer,
    AcceptResultSerializer,
    InvitationPreviewSerializer,
    mask_phone,
)

THROTTLE_SCOPE = "invitation_accept"


def _result_data(membership):
    return {
        "membership_id": membership.pk,
        "store_id": membership.store_id,
        "store_name": membership.store.name,
        "role_id": membership.role_id,
        "role_name": membership.role.name,
    }


def _preview_data(invitation, has_account):
    return {
        "store_name": invitation.store.name,
        "role_name": invitation.role.name,
        "phone_masked": mask_phone(invitation.phone_number),
        "expires_at": invitation.expires_at,
        "has_account": has_account,
    }


class InvitationPreviewView(PublicAPIView):
    """پیش‌نمایش دعوت: فروشگاه، نقش و اینکه کاربر حساب دارد یا نه."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE

    @extend_schema(
        request=AcceptInvitationSerializer,
        responses={200: InvitationPreviewSerializer},
    )
    def post(self, request):
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        invitation, has_account = services.preview_invitation(
            raw_token=serializer.validated_data["token"]
        )
        return Response(
            InvitationPreviewSerializer(_preview_data(invitation, has_account)).data
        )


class AcceptInvitationView(APIView):
    """قبول دعوت توسط کاربری که وارد حسابش شده است."""

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE

    @extend_schema(
        request=AcceptInvitationSerializer,
        responses={200: AcceptResultSerializer},
    )
    def post(self, request):
        serializer = AcceptInvitationSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        _, membership = services.accept_invitation_as_user(
            raw_token=serializer.validated_data["token"],
            user=request.user,
        )
        return Response(_result_data(membership))


class AcceptNewUserInvitationView(PublicAPIView):
    """
    قبول دعوت توسط کسی که هنوز حساب ندارد: حساب ساخته و عضو می‌شود.
    پاسخ مثل ثبت‌نام شامل user و توکن‌های ورود است.
    """

    throttle_classes = [ScopedRateThrottle]
    throttle_scope = THROTTLE_SCOPE

    @extend_schema(
        request=AcceptNewUserSerializer,
        responses={201: AcceptResultSerializer},
    )
    def post(self, request):
        serializer = AcceptNewUserSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        _, membership, user = services.accept_invitation_as_new_user(
            raw_token=data["token"],
            first_name=data["first_name"],
            last_name=data["last_name"],
            password=data["password"],
        )
        body = {
            **_result_data(membership),
            "user": UserSerializer(user).data,
            **account_services.issue_tokens(user),
        }
        return Response(body, status=status.HTTP_201_CREATED)