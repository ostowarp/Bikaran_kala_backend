from django.db.models import Prefetch, Q

from apps.catalog.common.text import split_search_terms
from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import (
    Barcode,
    CatalogProduct,
    ProductVariant,
    StoreProduct,
    StoreProductCategory,
    VariantBarcode,
)
from apps.catalog.products.selectors import visible_to_store_q


def _base(store):
    return (
        StoreProduct.objects.filter(store=store)
        .select_related(
            "variant__product__brand",
            "variant__product__category",
            "variant__product__unit",
            "tax_class",
        )
        .prefetch_related(
            "variant__option_values__attribute",
            "variant__option_values__option",
            "variant__variant_barcodes__barcode",
            "prices__currency",
            Prefetch(
                "category_links",
                queryset=StoreProductCategory.objects.select_related("store_category"),
            ),
        )
    )


def _barcode_q(code):
    """شرط تطابق بارکد دقیق روی کالاهای فروشگاه.

    بارکد وصل‌شده به واریانت، فقط همان واریانت‌ها را می‌آورد.
    بارکدی که به هیچ واریانتی وصل نیست، همهٔ واریانت‌های کالایش را می‌آورد.
    """
    linked = Q(
        variant_id__in=VariantBarcode.objects.filter(barcode__code=code).values(
            "variant_id"
        )
    )
    free = Barcode.objects.filter(code=code, variant_links__isnull=True).values(
        "product_id"
    )
    return linked | Q(variant__product_id__in=free)


def list_store_products(
    store, *, search=None, is_active=None, store_category_ids=None
):
    """کالاهای همین فروشگاه. جستجو: نام کالا، نام واریانت، کد داخلی، یا بارکد دقیق."""
    queryset = _base(store)
    if is_active is not None:
        queryset = queryset.filter(is_active=is_active)
    if store_category_ids is not None:
        queryset = queryset.filter(
            pk__in=StoreProductCategory.objects.filter(
                store_category_id__in=store_category_ids
            ).values("store_product_id")
        )
    terms = split_search_terms(search)
    if terms:
        condition = Q()
        for term in terms:
            condition &= (
                Q(variant__product__name__icontains=term)
                | Q(variant__name__icontains=term)
                | Q(sku__icontains=term)
            )
        joined = "".join(terms)
        if joined.isascii() and joined.isdigit():
            condition |= _barcode_q(joined)
        queryset = queryset.filter(condition)
    return queryset


def find_store_products_by_barcode(store, code):
    """جستجوی اسکن در POS: فقط کالاهای خود فروشگاه. خالی یعنی در فروشگاه نیست."""
    return _base(store).filter(_barcode_q(code))


def get_store_product(store, store_product_id):
    """کالای فروشگاه. شناسهٔ فروشگاه دیگر مثل نبودن است (۴۰۴)."""
    try:
        return _base(store).get(pk=store_product_id)
    except StoreProduct.DoesNotExist:
        raise CatalogItemNotFoundError("کالای فروشگاه پیدا نشد.") from None


def get_addable_variant(store, variant_id, code=None):
    """واریانتی که فروشگاه حق افزودنش را دارد.

    اگر کالا برای فروشگاه دیدنی باشد، کافی است. وگرنه فقط وقتی مجاز است
    که `code` بارکد دقیق همان کالا باشد (اثبات اینکه فروشنده کالا را دارد).
    """
    try:
        variant = ProductVariant.objects.select_related("product").get(pk=variant_id)
    except ProductVariant.DoesNotExist:
        raise CatalogItemNotFoundError("واریانت پیدا نشد.") from None
    allowed = CatalogProduct.objects.filter(
        visible_to_store_q(store), pk=variant.product_id
    ).exists()
    if not allowed and code is not None:
        allowed = Barcode.objects.filter(
            code=code, product_id=variant.product_id
        ).exists()
    if not allowed:
        raise CatalogItemNotFoundError("واریانت پیدا نشد.")
    return variant


def lookup_platform_by_barcode(code):
    """جستجوی بارکد در کل پلتفرم، در هر وضعیتی (مرحلهٔ ۲ اسکن POS).

    خروجی: (کالا، فهرست واریانت‌های فعال) یا None.
    بارکد وصل‌شده به واریانت، فقط همان واریانت‌ها را می‌آورد؛
    بارکدی که فقط روی کالاست، همهٔ واریانت‌های فعال را می‌آورد.
    کالای غیرفعال یا بدون واریانت فعال مثل نبودن است.
    """
    barcode = (
        Barcode.objects.select_related(
            "product__brand", "product__category", "product__unit"
        )
        .filter(code=code)
        .first()
    )
    if barcode is None or not barcode.product.is_active:
        return None
    variants = barcode.product.variants.filter(is_active=True)
    linked = VariantBarcode.objects.filter(barcode=barcode)
    if linked.exists():
        variants = variants.filter(pk__in=linked.values("variant_id"))
    variants = list(
        variants.prefetch_related(
            "option_values__attribute", "option_values__option"
        ).order_by("-is_default", "id")
    )
    if not variants:
        return None
    return barcode.product, variants


def added_variant_ids(store, variant_ids):
    """از میان این واریانت‌ها، شناسهٔ آن‌هایی که فروشگاه قبلاً اضافه کرده است."""
    return set(
        StoreProduct.objects.filter(
            store=store, variant_id__in=variant_ids
        ).values_list("variant_id", flat=True)
    )