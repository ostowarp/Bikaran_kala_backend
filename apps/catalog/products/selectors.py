from django.db.models import Q

from apps.catalog.common.text import split_search_terms
from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import Barcode, CatalogProduct, StoreProduct


def _base():
    return CatalogProduct.objects.select_related("brand", "category", "unit")


def _search_q(search):
    """شرط جستجو: همهٔ کلمه‌ها در نام باشند؛ اگر فقط رقم بود، بارکد دقیق هم می‌آید."""
    terms = split_search_terms(search)
    if not terms:
        return None
    condition = Q()
    for term in terms:
        condition &= Q(name__icontains=term)
    joined = "".join(terms)
    if joined.isascii() and joined.isdigit():
        condition |= Q(pk__in=Barcode.objects.filter(code=joined).values("product_id"))
    return condition


def _filtered(queryset, *, status, brand_id, category_id, is_active, search):
    if status:
        queryset = queryset.filter(status=status)
    if brand_id is not None:
        queryset = queryset.filter(brand_id=brand_id)
    if category_id is not None:
        queryset = queryset.filter(category_id=category_id)
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    search_q = _search_q(search)
    if search_q is not None:
        queryset = queryset.filter(search_q)
    return queryset


def visible_to_store_q(store):
    """شرط دیده‌شدن کالا برای یک فروشگاه.

    کالاهای ساختهٔ خود فروشگاه با هر وضعیتی، کالاهای تأییدشدهٔ فعال همه،
    و کالاهایی که فروشگاه برایشان StoreProduct ثبت کرده است.
    """
    own = Q(created_by_store=store)
    public = Q(status=CatalogProduct.Status.APPROVED, is_active=True)
    offered = Q(
        pk__in=StoreProduct.objects.filter(store=store).values("variant__product_id")
    )
    return own | public | offered


def list_products_for_admin(
    *, status=None, brand_id=None, category_id=None, is_active=None, search=None
):
    return _filtered(
        _base(),
        status=status,
        brand_id=brand_id,
        category_id=category_id,
        is_active=is_active,
        search=search,
    )


def list_products_for_store(
    store, *, status=None, brand_id=None, category_id=None, is_active=None, search=None
):
    return _filtered(
        _base().filter(visible_to_store_q(store)),
        status=status,
        brand_id=brand_id,
        category_id=category_id,
        is_active=is_active,
        search=search,
    )


def get_product_for_admin(product_id):
    try:
        return _base().get(pk=product_id)
    except CatalogProduct.DoesNotExist:
        raise CatalogItemNotFoundError("کالا پیدا نشد.")


def get_product_for_store(store, product_id):
    try:
        return _base().filter(visible_to_store_q(store)).get(pk=product_id)
    except CatalogProduct.DoesNotExist:
        raise CatalogItemNotFoundError("کالا پیدا نشد.")


def find_product_by_barcode(code):
    """صاحب بارکد در کل پلتفرم (برای ادمین). اگر نبود None."""
    return _base().filter(barcodes__code=code).first()


def find_visible_by_barcode(store, code):
    """صاحب بارکد فقط اگر برای این فروشگاه قابل‌دیدن باشد؛ وگرنه None."""
    return _base().filter(visible_to_store_q(store), barcodes__code=code).first()