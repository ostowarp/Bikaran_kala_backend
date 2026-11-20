from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.access.permissions import require_platform_permission
from apps.core.pagination import StandardPagination

from . import selectors, services
from .exceptions import (
    CatalogItemNotFoundError,
    CatalogValidationError,
    ImmutableFieldError,
)
from .serializers import (
    AttributeCreateSerializer,
    AttributeSerializer,
    AttributeUpdateSerializer,
    OptionCreateSerializer,
    OptionSerializer,
    OptionUpdateSerializer,
    UnitCreateSerializer,
    UnitSerializer,
    UnitUpdateSerializer,
)


# مجوز هر منبع: platform.catalog.<resource>.view  یا  .manage
# واحدها: resource = "unit"  |  ویژگی‌ها و گزینه‌ها: resource = "attribute"
UNIT = "unit"
ATTRIBUTE = "attribute"


def _check(request, resource, *, write):
    action = "manage" if write else "view"
    require_platform_permission(request.user, f"platform.catalog.{resource}.{action}")


def _parse_bool(value, name):
    if value is None or value == "":
        return None
    lowered = value.lower()
    if lowered in ("true", "1"):
        return True
    if lowered in ("false", "0"):
        return False
    raise CatalogValidationError(f"مقدار «{name}» باید true یا false باشد.")


def _paginate(request, queryset, serializer_class):
    paginator = StandardPagination()
    page = paginator.paginate_queryset(queryset, request)
    return paginator.get_paginated_response(serializer_class(page, many=True).data)


def _reject_immutable(data, names):
    found = sorted(set(names) & set(data.keys()))
    if found:
        raise ImmutableFieldError(
            "این فیلدها بعد از ساخت قابل تغییر نیستند: " + "، ".join(found)
        )


def _resolve_unit(unit_id):
    if unit_id is None:
        return None
    try:
        return selectors.get_unit(unit_id)
    except CatalogItemNotFoundError:
        raise CatalogValidationError("واحد انتخاب‌شده وجود ندارد.")


# ---------- واحد ----------


class UnitListCreateView(APIView):
    def get(self, request):
        _check(request, UNIT, write=False)
        is_active = _parse_bool(request.query_params.get("is_active"), "is_active")
        return _paginate(request, selectors.list_units(is_active=is_active), UnitSerializer)

    def post(self, request):
        _check(request, UNIT, write=True)
        serializer = UnitCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        unit = services.create_unit(actor=request.user, **serializer.validated_data)
        return Response(UnitSerializer(unit).data, status=status.HTTP_201_CREATED)


class UnitDetailView(APIView):
    def get(self, request, unit_id):
        _check(request, UNIT, write=False)
        return Response(UnitSerializer(selectors.get_unit(unit_id)).data)

    def patch(self, request, unit_id):
        _check(request, UNIT, write=True)
        _reject_immutable(request.data, ["code"])
        unit = selectors.get_unit(unit_id)
        serializer = UnitUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        unit = services.update_unit(
            actor=request.user, unit=unit, **serializer.validated_data
        )
        return Response(UnitSerializer(unit).data)


# ---------- ویژگی ----------


class AttributeListCreateView(APIView):
    def get(self, request):
        _check(request, ATTRIBUTE, write=False)
        is_active = _parse_bool(request.query_params.get("is_active"), "is_active")
        value_type = request.query_params.get("value_type") or None
        queryset = selectors.list_attributes(is_active=is_active, value_type=value_type)
        return _paginate(request, queryset, AttributeSerializer)

    def post(self, request):
        _check(request, ATTRIBUTE, write=True)
        serializer = AttributeCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = dict(serializer.validated_data)
        unit = _resolve_unit(data.pop("unit_id", None))
        attribute = services.create_attribute(actor=request.user, unit=unit, **data)
        attribute = selectors.get_attribute(attribute.pk)
        return Response(AttributeSerializer(attribute).data, status=status.HTTP_201_CREATED)


class AttributeDetailView(APIView):
    def get(self, request, attribute_id):
        _check(request, ATTRIBUTE, write=False)
        return Response(AttributeSerializer(selectors.get_attribute(attribute_id)).data)

    def patch(self, request, attribute_id):
        _check(request, ATTRIBUTE, write=True)
        _reject_immutable(request.data, ["code", "value_type"])
        attribute = selectors.get_attribute(attribute_id)
        serializer = AttributeUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        changes = dict(serializer.validated_data)
        if "unit_id" in changes:
            changes["unit"] = _resolve_unit(changes.pop("unit_id"))
        services.update_attribute(actor=request.user, attribute=attribute, **changes)
        return Response(AttributeSerializer(selectors.get_attribute(attribute_id)).data)


# ---------- گزینه ----------


class OptionListCreateView(APIView):
    def get(self, request, attribute_id):
        _check(request, ATTRIBUTE, write=False)
        attribute = selectors.get_attribute(attribute_id)
        is_active = _parse_bool(request.query_params.get("is_active"), "is_active")
        queryset = selectors.list_options(attribute, is_active=is_active)
        return _paginate(request, queryset, OptionSerializer)

    def post(self, request, attribute_id):
        _check(request, ATTRIBUTE, write=True)
        attribute = selectors.get_attribute(attribute_id)
        serializer = OptionCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        option = services.create_option(
            actor=request.user, attribute=attribute, **serializer.validated_data
        )
        return Response(OptionSerializer(option).data, status=status.HTTP_201_CREATED)


class OptionDetailView(APIView):
    def get(self, request, attribute_id, option_id):
        _check(request, ATTRIBUTE, write=False)
        attribute = selectors.get_attribute(attribute_id)
        return Response(OptionSerializer(selectors.get_option(attribute, option_id)).data)

    def patch(self, request, attribute_id, option_id):
        _check(request, ATTRIBUTE, write=True)
        _reject_immutable(request.data, ["value", "attribute", "attribute_id"])
        attribute = selectors.get_attribute(attribute_id)
        option = selectors.get_option(attribute, option_id)
        serializer = OptionUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        option = services.update_option(
            actor=request.user, option=option, **serializer.validated_data
        )
        return Response(OptionSerializer(option).data)