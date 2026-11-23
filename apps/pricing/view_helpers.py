from apps.core.pagination import StandardPagination
from apps.pricing.exceptions import PricingValidationError


def paginate(request, queryset, serializer_class):
    paginator = StandardPagination()
    page = paginator.paginate_queryset(queryset, request)
    return paginator.get_paginated_response(serializer_class(page, many=True).data)


def parse_bool(value, name):
    """مقدار query string را به True/False تبدیل می‌کند؛ خالی یعنی None."""
    if value is None or value == "":
        return None
    lowered = value.lower()
    if lowered in ("true", "1"):
        return True
    if lowered in ("false", "0"):
        return False
    raise PricingValidationError(f"مقدار «{name}» باید true یا false باشد.")


def reject_fields(data, names):
    """اگر یکی از فیلدهای ممنوع در داده بود، خطای واضح می‌دهد."""
    found = sorted(set(names) & set(data.keys()))
    if found:
        raise PricingValidationError(
            "این فیلدها قابل تغییر نیستند: " + "، ".join(found)
        )