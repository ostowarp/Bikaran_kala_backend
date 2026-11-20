from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import category_selectors
from .categories import services
from .admin_views import _resolve_unit
from .common.view_helpers import _check, _paginate, _parse_bool
from .category_serializers import CategorySerializer, CategoryWriteSerializer
from .exceptions import CatalogItemNotFoundError, CatalogValidationError

CATEGORY = "category"


def _resolve_parent(parent_id):
    if parent_id is None:
        return None
    try:
        return category_selectors.get_category(parent_id)
    except CatalogItemNotFoundError:
        raise CatalogValidationError("دستهٔ والد وجود ندارد.")


class CategoryListCreateView(APIView):
    def get(self, request):
        _check(request, CATEGORY, write=False)
        params = request.query_params
        is_active = _parse_bool(params.get("is_active"), "is_active")

        root_only = False
        parent_id = None
        parent_param = params.get("parent")
        if parent_param == "root":
            root_only = True
        elif parent_param:
            try:
                parent_id = int(parent_param)
            except ValueError:
                raise CatalogValidationError("مقدار «parent» باید عدد یا root باشد.")

        queryset = category_selectors.list_categories(
            is_active=is_active,
            parent_id=parent_id,
            root_only=root_only,
            search=params.get("search") or None,
        )
        return _paginate(request, queryset, CategorySerializer)

    def post(self, request):
        _check(request, CATEGORY, write=True)
        serializer = CategoryWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        parent = _resolve_parent(data.pop("parent_id", None))
        default_unit = _resolve_unit(data.pop("default_unit_id", None))
        category = services.create_category(
            actor=request.user, parent=parent, default_unit=default_unit, **data
        )
        category = category_selectors.get_category(category.pk)
        return Response(CategorySerializer(category).data, status=status.HTTP_201_CREATED)


class CategoryDetailView(APIView):
    def get(self, request, category_id):
        _check(request, CATEGORY, write=False)
        category = category_selectors.get_category(category_id)
        return Response(CategorySerializer(category).data)

    def patch(self, request, category_id):
        _check(request, CATEGORY, write=True)
        category = category_selectors.get_category(category_id)
        serializer = CategoryWriteSerializer(data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        if "parent_id" in changes:
            changes["parent"] = _resolve_parent(changes.pop("parent_id"))
        if "default_unit_id" in changes:
            changes["default_unit"] = _resolve_unit(changes.pop("default_unit_id"))
        services.update_category(actor=request.user, category=category, **changes)
        category = category_selectors.get_category(category_id)
        return Response(CategorySerializer(category).data)