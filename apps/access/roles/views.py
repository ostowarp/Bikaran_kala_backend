from django.db.models import Q
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.exceptions import NotFound
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.models import Role, Scope
from apps.access.permissions import get_store_with_permission

from . import selectors, services
from .serializers import RoleCreateSerializer, RoleSerializer, RoleUpdateSerializer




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
