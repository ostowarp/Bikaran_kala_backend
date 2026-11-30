from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, StoreCategory, StoreProduct
from apps.discounts.models import Discount


class DiscountTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.product = make_product(
            store=self.store,
            created_by=self.owner,
            name="Zorbax Alpha",
            status=CatalogProduct.Status.APPROVED,
        )
        self.variant = make_variant(self.product, name="Red", is_default=True)
        self.offer = StoreProduct.objects.create(
            store=self.store,
            variant=self.variant,
            created_by=self.owner,
        )
        self.shelf = StoreCategory.objects.create(store=self.store, name="Drinks")

    def discount(self, **values):
        """یک تخفیف می‌سازد. اگر هدف داده نشود، هدف همان کالای فروشگاه است."""
        values.setdefault("store", self.store)
        values.setdefault("created_by", self.owner)
        values.setdefault("percent", 10)
        if "store_product" not in values and "store_category" not in values:
            values["store_product"] = self.offer
        return Discount.objects.create(**values)