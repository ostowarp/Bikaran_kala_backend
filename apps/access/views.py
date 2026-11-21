"""
Viewهای دامنه access:
- فهرست ساختاریافته مجوزها (store یا platform)
- مجوزهای پلتفرم کاربر فعلی
- اعضای فروشگاه
- نقش‌های فروشگاه (مشاهده و ساخت)
- جزئیات نقش فروشگاه (مشاهده، ویرایش نام/مجوزها، حذف)
- مجوزهای کاربر فعلی در فروشگاه
"""
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services
from .permissions import get_store_for_member, get_store_with_permission
from .serializers import (
    CatalogModuleSerializer,
    CatalogQuerySerializer,
    MemberSerializer,
    MyPermissionsSerializer,
)


class PermissionCatalogView(APIView):
    """فهرست ساختاریافته مجوزهای سامانه (فروشگاه یا پلتفرم)."""

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="scope",
                type=str,
                enum=["store", "platform"],
                default="store",
                description="محدوده مجوزها: store یا platform",
            )
        ],
        responses={200: CatalogModuleSerializer(many=True)},
    )
    def get(self, request):
        query = CatalogQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        catalog = selectors.get_permission_catalog(query.validated_data["scope"])
        return Response(catalog)


class MyPlatformPermissionsView(APIView):
    """مجوزهای پلتفرم کاربر فعلی."""

    @extend_schema(responses={200: MyPermissionsSerializer})
    def get(self, request):
        codes = services.get_user_platform_permission_codes(request.user)
        return Response({"permissions": sorted(codes)})


class StoreMemberListView(APIView):
    """اعضای یک فروشگاه (نیاز به مجوز members.member.view)."""

    @extend_schema(responses={200: MemberSerializer(many=True)})
    def get(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, "members.member.view"
        )
        members = selectors.list_store_members(store)
        return Response(MemberSerializer(members, many=True).data)



class MyStorePermissionsView(APIView):
    """مجوزهای کاربر فعلی در این فروشگاه (برای فرانت‌اند)."""

    @extend_schema(responses={200: MyPermissionsSerializer})
    def get(self, request, store_id):
        store = get_store_for_member(request.user, store_id)
        codes = services.get_user_store_permission_codes(request.user, store)
        return Response({"permissions": sorted(codes)})