from drf_spectacular.utils import extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import get_store_with_permission

from . import selectors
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

