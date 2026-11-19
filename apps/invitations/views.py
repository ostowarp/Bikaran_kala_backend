"""
Viewهای دعوت‌نامهٔ فروشگاه (سمت مدیر):
- فهرست و ساخت دعوت
- لغو دعوت
- تمدید دعوت
"""
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.exceptions import InvalidRoleError
from apps.access.permissions import get_store_with_permission

from . import selectors, services
from .exceptions import InvitationNotFoundError
from .serializers import (
    InvitationCreatedSerializer,
    InvitationCreateSerializer,
    InvitationSerializer,
)

INVITE_PERMISSION = "members.member.invite"


def _data_with_token(invitation, raw_token):
    """داده‌ی دعوت + لینک خام (فقط برای پاسخ ساخت/تمدید)."""
    data = dict(InvitationSerializer(invitation).data)
    data["token"] = raw_token
    return data


def _get_invitation_or_404(store, invitation_id):
    invitation = selectors.get_store_invitation(store, invitation_id)
    if invitation is None:
        raise InvitationNotFoundError()
    return invitation


class StoreInvitationListView(APIView):
    """فهرست و ساخت دعوت‌نامه برای یک فروشگاه."""

    @extend_schema(responses={200: InvitationSerializer(many=True)})
    def get(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, INVITE_PERMISSION
        )
        invitations = selectors.list_store_invitations(store)
        return Response(InvitationSerializer(invitations, many=True).data)

    @extend_schema(
        request=InvitationCreateSerializer,
        responses={201: InvitationCreatedSerializer},
    )
    def post(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, INVITE_PERMISSION
        )
        serializer = InvitationCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        role = selectors.get_assignable_role(
            store, serializer.validated_data["role_id"]
        )
        if role is None:
            raise InvalidRoleError()

        invitation, raw_token = services.create_invitation(
            store=store,
            role=role,
            phone_number=serializer.validated_data["phone_number"],
            invited_by=request.user,
        )
        return Response(
            _data_with_token(invitation, raw_token),
            status=status.HTTP_201_CREATED,
        )


class StoreInvitationCancelView(APIView):
    """لغو یک دعوت‌نامهٔ در انتظار."""

    @extend_schema(request=None, responses={200: InvitationSerializer})
    def post(self, request, store_id, invitation_id):
        store = get_store_with_permission(
            request.user, store_id, INVITE_PERMISSION
        )
        invitation = _get_invitation_or_404(store, invitation_id)
        cancelled = services.cancel_invitation(
            invitation=invitation, actor=request.user
        )
        return Response(InvitationSerializer(cancelled).data)


class StoreInvitationRenewView(APIView):
    """تمدید دعوت‌نامه: دعوت قدیمی لغو و لینک تازه ساخته می‌شود."""

    @extend_schema(request=None, responses={201: InvitationCreatedSerializer})
    def post(self, request, store_id, invitation_id):
        store = get_store_with_permission(
            request.user, store_id, INVITE_PERMISSION
        )
        invitation = _get_invitation_or_404(store, invitation_id)
        new_invitation, raw_token = services.renew_invitation(
            invitation=invitation, actor=request.user
        )
        return Response(
            _data_with_token(new_invitation, raw_token),
            status=status.HTTP_201_CREATED,
        )