from django.db.models import Count, Q

from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import Category


def _categories():
    parents = "__".join(["parent"] * (Category.MAX_DEPTH - 1))
    return (
        Category.objects.select_related(parents)
        .annotate(children_count=Count("children"))
        .order_by("sort_order", "id")
    )


def list_categories(*, is_active=None, parent_id=None, root_only=False, search=None):
    queryset = _categories()
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    if root_only:
        queryset = queryset.filter(parent__isnull=True)
    elif parent_id is not None:
        queryset = queryset.filter(parent_id=parent_id)
    if search:
        queryset = queryset.filter(Q(name__icontains=search) | Q(slug__icontains=search))
    return queryset


def get_category(category_id):
    try:
        return _categories().get(pk=category_id)
    except Category.DoesNotExist:
        raise CatalogItemNotFoundError()