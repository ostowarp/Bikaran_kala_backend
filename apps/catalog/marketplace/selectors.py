from django.db.models import (
    Count,
    Exists,
    F,
    IntegerField,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.catalog.categories.attribute_selectors import effective_links
from apps.catalog.common.text import split_search_terms
from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import (
    Attribute,
    AttributeOption,
    Brand,
    CatalogProduct,
    Category,
    CategoryAttribute,
    PriceKind,
    ProductImage,
    ProductSpecValue,
    StorePrice,
    StoreProduct,
    VariantOptionValue,
)
from apps.discounts.price_queries import apply_percent, best_ends_at, best_percent
from apps.pricing.models import ExchangeRate, StorePricingSettings
from apps.sellers.models import SellerStatus
from apps.stores.models import StoreStatus

from .pricing import format_rial, rounding_units, sale_price_rial


def _has_sellable_sale_price():
    """قیمت فروش باید با ارز فعال، به مبلغ ریالی بیشتر از صفر برسد."""
    current_rate = (
        ExchangeRate.objects.filter(
            currency_id=OuterRef("currency_id"), effective_from__lte=timezone.now()
        )
        .order_by("-effective_from", "-id")
        .values("rate_to_irr")[:1]
    )
    unit = Coalesce(
        "store_product__store__pricing_settings__rounding_unit",
        StorePricingSettings().rounding_unit,
        output_field=IntegerField(),
    )
    return Exists(
        StorePrice.objects.filter(
            store_product=OuterRef("pk"),
            kind=PriceKind.SALE,
            currency__is_active=True,
        )
        .alias(raw_rial=F("amount") * Subquery(current_rate))
        .filter(Q(currency__is_base=True) | Q(raw_rial__gte=unit))
    )


def visible_offers():
    """همهٔ پیشنهادهایی که خریدار اجازهٔ دیدنشان را دارد (فیلتر امنیتی بازارگاه)."""
    return StoreProduct.objects.filter(
        online_enabled=True,
        is_active=True,
        store__status=StoreStatus.ACTIVE,
        store__seller__status=SellerStatus.ACTIVE,
        variant__is_active=True,
        variant__product__is_active=True,
        variant__product__status=CatalogProduct.Status.APPROVED,
    ).filter(_has_sellable_sale_price())


def _inactive_category_lookups():
    """مسیرهای is_active برای دسته و همهٔ والدهای ممکنش (به اندازهٔ MAX_DEPTH)."""
    lookups = []
    path = "category"
    for _ in range(Category.MAX_DEPTH):
        lookups.append(f"{path}__is_active")
        path += "__parent"
    return lookups


def list_marketplace_products(*, category_ids=None, brand_id=None, search=None):
    """کالاهای کاتالوگ که حداقل یک پیشنهاد قابل نمایش دارند.
    هر ردیف فیلد store_count دارد: تعداد فروشگاه‌های متفاوت.
    """
    store_totals = (
        visible_offers()
        .filter(variant__product_id=OuterRef("pk"))
        .order_by()
        .values("variant__product_id")
        .annotate(total=Count("store", distinct=True))
        .values("total")
    )
    queryset = (
        CatalogProduct.objects.filter(
            is_active=True, status=CatalogProduct.Status.APPROVED
        )
        .annotate(
            store_count=Coalesce(
                Subquery(store_totals, output_field=IntegerField()), 0
            )
        )
        .filter(store_count__gt=0)
        .select_related("brand", "category")
        .prefetch_related(
            Prefetch("images", queryset=_public_images(), to_attr="public_images")
        )
        .order_by("-created_at", "id")
    )
    for lookup in _inactive_category_lookups():
        queryset = queryset.exclude(**{lookup: False})
    queryset = queryset.exclude(brand__is_active=False)
    if category_ids is not None:
        queryset = queryset.filter(category_id__in=category_ids)
    if brand_id is not None:
        queryset = queryset.filter(brand_id=brand_id)
    terms = split_search_terms(search)
    if terms:
        condition = Q()
        for term in terms:
            condition &= (
                Q(name__icontains=term)
                | Q(english_name__icontains=term)
                | Q(description__icontains=term)
                | Q(brand__name__icontains=term)
                | Q(category__name__icontains=term)
            )
        queryset = queryset.filter(condition)
    return queryset


def get_marketplace_product(product_id):
    """جزئیات یک کالای قابل نمایش؛ در غیر این صورت ۴۰۴."""
    try:
        return (
            list_marketplace_products()
            .prefetch_related("spec_values")
            .get(pk=product_id)
        )
    except CatalogProduct.DoesNotExist:
        raise CatalogItemNotFoundError("کالا پیدا نشد.") from None


def list_product_offers(product):
    """پیشنهادهای قابل نمایش یک کالا. فقط قیمت sale بارگذاری می‌شود (sale_prices)."""
    return (
        visible_offers()
        .filter(variant__product=product)
        .select_related("store", "variant")
        .prefetch_related(
            Prefetch(
                "prices",
                queryset=StorePrice.objects.filter(
                    kind=PriceKind.SALE
                ).select_related("currency"),
                to_attr="sale_prices",
            )
        )
        .annotate(
            discount_percent=best_percent(OuterRef("store_id"), OuterRef("pk")),
            discount_ends_at=best_ends_at(OuterRef("store_id"), OuterRef("pk")),
        )
        .order_by("variant_id", "id")
    )


def _public_images():
    """عکس عمومی کالا یا عکس واریانتی که همین کالا برایش پیشنهاد دیدنی دارد."""
    has_offer = visible_offers().filter(
        variant_id=OuterRef("variant_id"),
        variant__product_id=OuterRef("product_id"),
    )
    return ProductImage.objects.filter(Q(variant_id__isnull=True) | Exists(has_offer))


def get_marketplace_detail(product_id):
    product = get_marketplace_product(product_id)
    offers = list(
        list_product_offers(product).prefetch_related(
            "variant__option_values__attribute",
            "variant__option_values__option",
        )
    )
    units = rounding_units(offer.store_id for offer in offers)
    by_variant = {}
    store_ids = set()
    best = None

    for offer in offers:
        value = sale_price_rial(offer, units)
        if value is None:
            continue
        if offer.variant_id not in by_variant:
            variant = offer.variant
            variant.public_offers = []
            by_variant[variant.pk] = variant
        percent = offer.discount_percent or 0
        final = apply_percent(value, percent)
        offer.price_rial = format_rial(final)
        offer.price_before_discount_rial = format_rial(value) if percent else None
        if best is None or final < best[0]:
            best = (final, value, percent, offer.discount_ends_at)
        by_variant[offer.variant_id].public_offers.append(offer)
        store_ids.add(offer.store_id)

    if not by_variant:
        raise CatalogItemNotFoundError("کالا پیدا نشد.")

    product.public_variants = list(by_variant.values())
    product.store_count = len(store_ids)
    product.min_price = best[0]
    product.price_before_discount = best[1] if best[2] else None
    product.discount_percent = best[2] or None
    product.discount_ends_at = best[3] if best[2] else None
    product.public_images = [
        image for image in product.public_images
        if image.variant_id is None or image.variant_id in by_variant
    ]
    return product


def category_with_descendant_ids(category_id):
    """شناسهٔ دسته و همهٔ زیرشاخه‌هایش (دسته‌های پلتفرم حداکثر ۵ سطح‌اند)."""
    result = [category_id]
    level = [category_id]
    while level:
        level = list(
            Category.objects.filter(parent_id__in=level).values_list("pk", flat=True)
        )
        result.extend(level)
    return result


def list_marketplace_brand_options(*, category_ids=None):
    """برندهای فعالی که حداقل یک کالای قابل‌نمایش دارند، با product_count.
    category_ids اگر داده شود فقط کالاهای همان دسته‌ها شمرده می‌شوند.
    """
    product_ids = list_marketplace_products(category_ids=category_ids).values("pk")
    return (
        Brand.objects.filter(is_active=True, products__in=product_ids)
        .annotate(product_count=Count("products", distinct=True))
        .order_by("name", "id")
    )


def _filterable_links(category):
    """ردیف‌های قابل فیلتر با ویژگی گزینه‌دار.
    اگر ویژگی در والد و فرزند هر دو ثبت شده، ردیف دستهٔ نزدیک‌تر می‌ماند.
    """
    nearest = {}
    for link in effective_links(category):
        nearest[link.attribute_id] = link
    return [
        link
        for link in nearest.values()
        if link.is_filterable and link.attribute.value_type in Attribute.OPTION_TYPES
    ]


def _spec_option_counts(product_pks, attribute_ids):
    rows = (
        ProductSpecValue.objects.filter(
            product_id__in=product_pks,
            attribute_id__in=attribute_ids,
            option__isnull=False,
        )
        .order_by()
        .values("option_id")
        .annotate(total=Count("product", distinct=True))
    )
    return {row["option_id"]: row["total"] for row in rows}


def _variant_option_counts(product_pks, attribute_ids):
    rows = (
        VariantOptionValue.objects.filter(
            variant_id__in=visible_offers().values("variant_id"),
            variant__product_id__in=product_pks,
            attribute_id__in=attribute_ids,
        )
        .order_by()
        .values("option_id")
        .annotate(total=Count("variant__product", distinct=True))
    )
    return {row["option_id"]: row["total"] for row in rows}


def list_marketplace_attribute_options(*, category_id=None):
    """فیلترهای مشخصات یک دسته (با زیرشاخه‌ها). بدون دسته یا ناشناخته: فهرست خالی."""
    if category_id is None:
        return []
    category = Category.objects.filter(pk=category_id).first()
    if category is None:
        return []
    links = _filterable_links(category)
    if not links:
        return []
    product_pks = list_marketplace_products(
        category_ids=category_with_descendant_ids(category_id)
    ).values("pk")
    spec_ids = [
        link.attribute_id for link in links if link.role == CategoryAttribute.Role.SPEC
    ]
    variant_ids = [
        link.attribute_id
        for link in links
        if link.role == CategoryAttribute.Role.VARIANT
    ]
    counts = {}
    if spec_ids:
        counts.update(_spec_option_counts(product_pks, spec_ids))
    if variant_ids:
        counts.update(_variant_option_counts(product_pks, variant_ids))
    options = AttributeOption.objects.filter(
        attribute_id__in=[link.attribute_id for link in links],
        is_active=True,
        pk__in=list(counts),
    )
    by_attribute = {}
    for option in options:
        by_attribute.setdefault(option.attribute_id, []).append(
            {
                "id": option.pk,
                "name": option.label,
                "color_code": option.color_code,
                "product_count": counts[option.pk],
            }
        )
    result = []
    for link in links:
        option_list = by_attribute.get(link.attribute_id)
        if option_list:
            result.append(
                {
                    "id": link.attribute_id,
                    "name": link.attribute.name,
                    "value_type": link.attribute.value_type,
                    "options": option_list,
                }
            )
    return result


def filter_by_options(queryset, option_ids):
    """گزینه‌های یک ویژگی «یا»، ویژگی‌های متفاوت «و». شناسهٔ ناشناخته: خالی."""
    if not option_ids:
        return queryset
    wanted = set(option_ids)
    pairs = list(
        AttributeOption.objects.filter(pk__in=wanted).values_list("attribute_id", "pk")
    )
    if len(pairs) != len(wanted):
        return queryset.none()
    groups = {}
    for attribute_id, option_id in pairs:
        groups.setdefault(attribute_id, []).append(option_id)
    visible_variants = visible_offers().values("variant_id")
    for group in groups.values():
        queryset = queryset.filter(
            Exists(
                ProductSpecValue.objects.filter(
                    product_id=OuterRef("pk"), option_id__in=group
                )
            )
            | Exists(
                VariantOptionValue.objects.filter(
                    variant__product_id=OuterRef("pk"),
                    option_id__in=group,
                    variant_id__in=visible_variants,
                )
            )
        )
    return queryset
