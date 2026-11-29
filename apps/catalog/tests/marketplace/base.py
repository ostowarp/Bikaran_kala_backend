from decimal import Decimal
from django.core.cache import cache

from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import (
    CatalogProduct,
    PriceKind,
    ProductSpecValue,
    StorePrice,
    StoreProduct,
    VariantOptionValue,
)
from apps.pricing.factories import get_base_currency
from apps.sellers.models import Seller, SellerStatus
from apps.stores.models import Store, StoreStatus

Status = CatalogProduct.Status
MISSING_ID = 999999


def make_active_store():
    """(صاحب، فروشگاه) با فروشگاه و فروشنده‌ای که هر دو ACTIVE هستند."""
    owner, store = make_store()
    Seller.objects.filter(pk=store.seller_id).update(status=SellerStatus.ACTIVE)
    Store.objects.filter(pk=store.pk).update(status=StoreStatus.ACTIVE)
    store.refresh_from_db()
    return owner, store


class MarketplaceTestBase(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.owner, self.store = make_active_store()
        self.product = make_product(
            store=self.store,
            created_by=self.owner,
            name="Zorbax Alpha",
            status=Status.APPROVED,
        )
        self.variant = make_variant(self.product, name="Red", is_default=True)
        self.rial = get_base_currency()

    def set_price(self, item, amount, *, kind=PriceKind.SALE, currency=None):
        return StorePrice.objects.create(
            store_product=item,
            kind=kind,
            amount=Decimal(amount),
            currency=currency or self.rial,
            updated_by=self.owner,
        )

    def offer(self, variant=None, store=None, *, price="100000", currency=None, **values):
        """پیشنهاد آنلاین کامل (کلید روشن و قیمت sale). price=None یعنی بدون قیمت."""
        values.setdefault("online_enabled", True)
        item = StoreProduct.objects.create(
            store=store or self.store,
            variant=variant or self.variant,
            created_by=self.owner,
            **values,
        )
        if price is not None:
            self.set_price(item, price, currency=currency)
        return item

    def ids(self, queryset):
        return {row.pk for row in queryset}

    def listed_product(self, category=None, *, offer=True):
        """کالای APPROVED با یک واریانت (و پیشنهاد قابل نمایش). (کالا، واریانت) برمی‌گردد."""
        product = make_product(
            store=self.store,
            created_by=self.owner,
            status=Status.APPROVED,
            category=category,
        )
        variant = make_variant(product, name="V", is_default=True)
        if offer:
            self.offer(variant)
        return product, variant

    def add_spec(self, product, option):
        return ProductSpecValue.objects.create(
            product=product, attribute=option.attribute, option=option
        )

    def add_variant_option(self, variant, option):
        return VariantOptionValue.objects.create(
            variant=variant, attribute=option.attribute, option=option
        )