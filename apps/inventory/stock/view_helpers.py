"""Small helpers shared by the stock views."""

from apps.core.pagination import StandardPagination


def read_query(serializer_class, request):
    """Validate query params; a bad value gives 400."""
    serializer = serializer_class(data=request.query_params)
    serializer.is_valid(raise_exception=True)
    return serializer.validated_data


def paginate(request, queryset, serializer_class, context=None):
    paginator = StandardPagination()
    page = paginator.paginate_queryset(queryset, request)
    return paginator.get_paginated_response(
        serializer_class(page, many=True, context=context or {}).data
    )