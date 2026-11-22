from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import Brand, BrandRequest



def list_brands(*, is_active=None, search=None):
    queryset = Brand.objects.all()
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    if search:
        queryset = queryset.filter(name__icontains=search)
    return queryset




def get_brand(brand_id):
    try:
        return Brand.objects.get(pk=brand_id)
    except Brand.DoesNotExist:
        raise CatalogItemNotFoundError("برند پیدا نشد.")




def list_brand_requests(*, status=None, store_id=None):
    queryset = BrandRequest.objects.select_related("brand")
    if status:
        queryset = queryset.filter(status=status)
    if store_id is not None:
        queryset = queryset.filter(store_id=store_id)
    return queryset




def get_brand_request(request_id):
    try:
        return BrandRequest.objects.select_related("brand").get(pk=request_id)
    except BrandRequest.DoesNotExist:
        raise CatalogItemNotFoundError("درخواست برند پیدا نشد.")
