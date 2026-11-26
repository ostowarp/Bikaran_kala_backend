from apps.access.permissions import require_platform_permission
from apps.core.pagination import StandardPagination

from apps.catalog.exceptions import CatalogValidationError, ImmutableFieldError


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


def _paginate(request, queryset, serializer_class, *, context=None):
    paginator = StandardPagination()
    page = paginator.paginate_queryset(queryset, request)
    serializer = serializer_class(page, many=True, context=context or {})
    return paginator.get_paginated_response(serializer.data)


def _reject_immutable(data, names):
    found = sorted(set(names) & set(data.keys()))
    if found:
        raise ImmutableFieldError(
            "این فیلدها بعد از ساخت قابل تغییر نیستند: " + "، ".join(found)
        )
