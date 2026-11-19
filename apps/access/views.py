"""
Viewهای دامنه access:
- فهرست ساختاریافته مجوزها (store یا platform)
- مجوزهای پلتفرم کاربر فعلی
- اعضای فروشگاه
- نقش‌های فروشگاه (مشاهده و ساخت)
- جزئیات نقش فروشگاه (مشاهده، ویرایش نام/مجوزها، حذف)
- مجوزهای کاربر فعلی در فروشگاه
"""
from django.db.models import Q
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from . import selectors, services
from .models import Role, Scope
from .permissions import get_store_for_member, get_store_with_permission
from .serializers import (
    CatalogModuleSerializer,
    CatalogQuerySerializer,
    MemberSerializer,
    MyPermissionsSerializer,
    RoleCreateSerializer,
    RoleSerializer,
    RoleUpdateSerializer,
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


class StoreRoleListView(APIView):
    """نقش‌های یک فروشگاه (مشاهده و ایجاد)."""

    @extend_schema(responses={200: RoleSerializer(many=True)})
    def get(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, "members.role.view"
        )
        roles = selectors.list_store_roles(store)
        return Response(RoleSerializer(roles, many=True).data)

    @extend_schema(
        request=RoleCreateSerializer,
        responses={201: RoleSerializer},
    )
    def post(self, request, store_id):
        store = get_store_with_permission(
            request.user, store_id, "members.role.manage"
        )
        serializer = RoleCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        role = services.create_store_role(
            store=store,
            name=serializer.validated_data["name"],
            permission_codes=serializer.validated_data["permission_codes"],
            actor=request.user,
        )
        return Response(RoleSerializer(role).data, status=status.HTTP_201_CREATED)


class StoreRoleDetailView(APIView):
    """مشاهده، ویرایش و حذف یک نقش در فروشگاه."""

    def _get_role(self, store, role_id):
        role = (
            Role.objects.filter(scope=Scope.STORE)
            .filter(Q(store__isnull=True) | Q(store=store))
            .prefetch_related("permissions")
            .filter(pk=role_id)
            .first()
        )
        if role is None:
            raise NotFound("نقش پیدا نشد.")
        return role

    @extend_schema(responses={200: RoleSerializer})
    def get(self, request, store_id, role_id):
        store = get_store_with_permission(
            request.user, store_id, "members.role.view"
        )
        role = self._get_role(store, role_id)
        return Response(RoleSerializer(role).data)

    @extend_schema(
        request=RoleUpdateSerializer,
        responses={200: RoleSerializer},
    )
    def patch(self, request, store_id, role_id):
        store = get_store_with_permission(
            request.user, store_id, "members.role.manage"
        )
        role = self._get_role(store, role_id)
        serializer = RoleUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        updated = services.update_store_role(
            role=role,
            name=serializer.validated_data.get("name"),
            permission_codes=serializer.validated_data.get("permission_codes"),
            actor=request.user,
        )
        return Response(RoleSerializer(updated).data)

    @extend_schema(responses={204: None})
    def delete(self, request, store_id, role_id):
        store = get_store_with_permission(
            request.user, store_id, "members.role.manage"
        )
        role = self._get_role(store, role_id)
        services.delete_store_role(role=role, actor=request.user)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MyStorePermissionsView(APIView):
    """مجوزهای کاربر فعلی در این فروشگاه (برای فرانت‌اند)."""

    @extend_schema(responses={200: MyPermissionsSerializer})
    def get(self, request, store_id):
        store = get_store_for_member(request.user, store_id)
        codes = services.get_user_store_permission_codes(request.user, store)
        return Response({"permissions": sorted(codes)})