from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.exceptions import MemberNotFoundError
from apps.access.permissions import get_store_with_permission

from . import selectors, services
from .serializers import MemberSerializer


class StoreMemberListView(APIView):
    """اعضای یک فروشگاه (نیاز به مجوز members.member.view)."""

    @extend_schema(responses={200: MemberSerializer(many=True)})
    def get(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, "members.member.view"
        )
        members = selectors.list_store_members(store)
        return Response(MemberSerializer(members, many=True).data)


DEACTIVATE_PERMISSION = "members.member.deactivate"


class StoreMemberDeactivateView(APIView):
    """غیرفعال‌کردن یک عضو فروشگاه (نیاز به members.member.deactivate)."""

    @extend_schema(request=None, responses={200: MemberSerializer})
    def post(self, request, store_id, user_id):
        store = get_store_with_permission(
            request.user, store_id, DEACTIVATE_PERMISSION
        )
        membership = selectors.get_store_member(store, user_id)
        if membership is None:
            raise MemberNotFoundError()
        updated = services.deactivate_store_member(
            store=store, user=membership.user, actor=request.user
        )
        return Response(MemberSerializer(updated).data)