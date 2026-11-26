from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog.common.view_helpers import _parse_bool
from apps.catalog.products.seller_views import UPDATE_PERMISSION, _store_for

from . import category_selectors, category_services
from .category_input_serializers import (
    StoreCategoryCreateSerializer,
    StoreCategoryUpdateSerializer,
)
from .category_serializers import StoreCategorySerializer


def _context(store):
    return {"depths": category_selectors.category_depths(store)}


def _find_parent(store, parent_id):
    if parent_id is None:
        return None
    return category_selectors.get_store_category(store, parent_id)


def _item_response(store, category_id, *, status_code=status.HTTP_200_OK):
    """دسته را تازه از دیتابیس می‌خواند (با product_count و depth)."""
    category = category_selectors.get_store_category(store, category_id)
    data = StoreCategorySerializer(category, context=_context(store)).data
    return Response(data, status=status_code)


class StoreCategoryListCreateView(APIView):
    """GET: همهٔ دسته‌های فروشگاه به‌صورت فهرست تخت (بدون صفحه‌بندی؛ فرانت درخت می‌سازد).
    POST: ساخت دسته (مجوز update).
    """

    def get(self, request, store_id):
        store = _store_for(request, store_id)
        queryset = category_selectors.list_store_categories(
            store,
            is_active=_parse_bool(request.query_params.get("is_active"), "is_active"),
        )
        data = StoreCategorySerializer(
            queryset, many=True, context=_context(store)
        ).data
        return Response(data)

    def post(self, request, store_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        serializer = StoreCategoryCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        parent = _find_parent(store, data["parent_id"])
        category = category_services.create_store_category(
            actor=request.user,
            store=store,
            name=data["name"],
            parent=parent,
            sort_order=data["sort_order"],
        )
        return _item_response(
            store, category.pk, status_code=status.HTTP_201_CREATED
        )


class StoreCategoryDetailView(APIView):
    """GET: جزئیات. PATCH: نام، ترتیب، فعال بودن و پدر (مجوز update)."""

    def get(self, request, store_id, category_id):
        store = _store_for(request, store_id)
        return _item_response(store, category_id)

    def patch(self, request, store_id, category_id):
        store = _store_for(request, store_id, UPDATE_PERMISSION)
        category = category_selectors.get_store_category(store, category_id)
        serializer = StoreCategoryUpdateSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        if "parent_id" in changes:
            changes["parent"] = _find_parent(store, changes.pop("parent_id"))
        category_services.update_store_category(
            actor=request.user, store=store, category=category, **changes
        )
        return _item_response(store, category_id)