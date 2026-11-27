from django.db.models import (
    Count,
    Exists,
    IntegerField,
    OuterRef,
    Prefetch,
    Q,
    Subquery,
)
from django.db.models.functions import Coalesce
from django.utils import timezone

from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.models import CatalogProduct, PriceKind, StorePrice, StoreProduct
from apps.pricing.models import ExchangeRate
from apps.sellers.models import SellerStatus
from apps.stores.models import StoreStatus


def _has_sellable_sale_price():
    """قیمت sale با ارز فعال که یا ارز پایه است یا نرخ شروع‌شده دارد."""
    has_rate = ExchangeRate.objects.filter(
        currency=OuterRef("currency"), effective_from__lte=timezone.now()
    )
    return Exists(
        StorePrice.objects.filter(
            store_product=OuterRef("pk"),
            kind=PriceKind.SALE,
            currency__is_active=True,
        ).filter(Q(currency__is_base=True) | Exists(has_rate))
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


def list_marketplace_products():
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
    return (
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
    )


def get_marketplace_product(product_id):
    """جزئیات یک کالای قابل نمایش؛ در غیر این صورت ۴۰۴."""
    try:
        return list_marketplace_products().get(pk=product_id)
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
        .order_by("variant_id", "id")
    )