from apps.catalog.models import StoreCategory, StoreProductCategory

from .base import StoreProductTestBase


class StoreCategoryTestBase(StoreProductTestBase):
    def shelf(self, name="Drinks", parent=None, store=None, **values):
        return StoreCategory.objects.create(
            store=store or self.store, name=name, parent=parent, **values
        )

    def attach(self, store_product, category):
        return StoreProductCategory.objects.create(
            store_product=store_product, store_category=category
        )