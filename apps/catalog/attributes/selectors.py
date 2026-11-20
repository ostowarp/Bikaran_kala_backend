from django.db.models import Count

from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import Attribute, Unit


def list_units(*, is_active=None):
    queryset = Unit.objects.all()
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    return queryset


def get_unit(unit_id):
    try:
        return Unit.objects.get(pk=unit_id)
    except Unit.DoesNotExist:
        raise CatalogItemNotFoundError("واحد پیدا نشد.")


def _attributes():
    return (
        Attribute.objects.select_related("unit")
        .annotate(options_count=Count("options"))
        .order_by("sort_order", "id")
    )


def list_attributes(*, is_active=None, value_type=None):
    queryset = _attributes()
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    if value_type:
        queryset = queryset.filter(value_type=value_type)
    return queryset


def get_attribute(attribute_id):
    try:
        return _attributes().get(pk=attribute_id)
    except Attribute.DoesNotExist:
        raise CatalogItemNotFoundError("ویژگی پیدا نشد.")


def list_options(attribute, *, is_active=None):
    queryset = attribute.options.all()
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    return queryset


def get_option(attribute, option_id):
    try:
        return attribute.options.get(pk=option_id)
    except attribute.options.model.DoesNotExist:
        raise CatalogItemNotFoundError("گزینه پیدا نشد.")