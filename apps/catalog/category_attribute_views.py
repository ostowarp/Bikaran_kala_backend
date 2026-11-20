from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from . import category_attribute_selectors, selectors
from .categories import selectors as category_selectors
from .common.view_helpers import _check, _paginate, _parse_bool, _reject_immutable
from .category_attribute_serializers import (
    CategoryAttributeCreateSerializer,
    CategoryAttributeSerializer,
    CategoryAttributeUpdateSerializer,
    EffectiveCategoryAttributeSerializer,
)
from .categories.attribute_services import  (
    add_category_attribute,
    update_category_attribute,
)
from .exceptions import CatalogItemNotFoundError, CatalogValidationError
from .models import CategoryAttribute

CATEGORY = "category"


def _resolve_attribute(attribute_id):
    try:
        return selectors.get_attribute(attribute_id)
    except CatalogItemNotFoundError:
        raise CatalogValidationError("ویژگی انتخاب‌شده وجود ندارد.")


class CategoryAttributeListCreateView(APIView):
    def get(self, request, category_id):
        _check(request, CATEGORY, write=False)
        category = category_selectors.get_category(category_id)
        is_active = _parse_bool(request.query_params.get("is_active"), "is_active")
        role = request.query_params.get("role") or None
        if role and role not in CategoryAttribute.Role.values:
            raise CatalogValidationError("مقدار «role» معتبر نیست.")
        queryset = category_attribute_selectors.list_category_links(
            category, is_active=is_active, role=role
        )
        return _paginate(request, queryset, CategoryAttributeSerializer)

    def post(self, request, category_id):
        _check(request, CATEGORY, write=True)
        category = category_selectors.get_category(category_id)
        serializer = CategoryAttributeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        attribute = _resolve_attribute(data.pop("attribute_id"))
        link = add_category_attribute(
            actor=request.user, category=category, attribute=attribute, **data
        )
        return Response(
            CategoryAttributeSerializer(link).data, status=status.HTTP_201_CREATED
        )


class CategoryAttributeDetailView(APIView):
    def get(self, request, category_id, link_id):
        _check(request, CATEGORY, write=False)
        category = category_selectors.get_category(category_id)
        link = category_attribute_selectors.get_category_link(category, link_id)
        return Response(CategoryAttributeSerializer(link).data)

    def patch(self, request, category_id, link_id):
        _check(request, CATEGORY, write=True)
        _reject_immutable(
            request.data, ["category", "category_id", "attribute", "attribute_id"]
        )
        category = category_selectors.get_category(category_id)
        link = category_attribute_selectors.get_category_link(category, link_id)
        serializer = CategoryAttributeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        update_category_attribute(
            actor=request.user, link=link, **serializer.validated_data
        )
        link = category_attribute_selectors.get_category_link(category, link_id)
        return Response(CategoryAttributeSerializer(link).data)


class EffectiveCategoryAttributesView(APIView):
    def get(self, request, category_id):
        _check(request, CATEGORY, write=False)
        category = category_selectors.get_category(category_id)
        links = category_attribute_selectors.effective_links(category)
        data = EffectiveCategoryAttributeSerializer(
            links, many=True, context={"category_id": category.pk}
        ).data
        return Response({"results": data})