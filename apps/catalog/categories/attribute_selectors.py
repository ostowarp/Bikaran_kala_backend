from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import CategoryAttribute
from .services import _ancestor_ids


def _links():
    return CategoryAttribute.objects.select_related(
        "attribute__unit", "category"
    ).order_by("sort_order", "id")


def list_category_links(category, *, is_active=None, role=None):
    queryset = _links().filter(category=category)
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    if role:
        queryset = queryset.filter(role=role)
    return queryset


def get_category_link(category, link_id):
    try:
        return _links().get(category=category, pk=link_id)
    except CategoryAttribute.DoesNotExist:
        raise CatalogItemNotFoundError()


def effective_links(category):
    """ویژگی‌های مؤثر: ردیف‌های فعال خود دسته و والدها (از ریشه به پایین)."""
    chain = [*reversed(_ancestor_ids(category)), category.pk]
    position = {category_id: index for index, category_id in enumerate(chain)}
    links = list(
        _links().filter(
            category_id__in=chain, is_active=True, attribute__is_active=True
        )
    )
    links.sort(key=lambda link: (position[link.category_id], link.sort_order, link.id))
    return links