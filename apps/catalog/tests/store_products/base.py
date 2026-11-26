from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, StoreProduct, VariantBarcode

Status = CatalogProduct.Status
CODE_A = "6260000000011"
CODE_B = "6260000000028"
MISSING_ID = 999999


class StoreProductTestBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.other_owner, self.other_store = make_store()
        self.product = make_product(
            store=self.store,
            created_by=self.owner,
            name="Zorbax Alpha",
            status=Status.APPROVED,
        )
        self.red = make_variant(self.product, name="Red", is_default=True)
        self.blue = make_variant(self.product, name="Blue")

    def offer(self, variant, store=None, **values):
        return StoreProduct.objects.create(
            store=store or self.store,
            variant=variant,
            created_by=self.owner,
            **values,
        )

    def link(self, variant, barcode, primary=False):
        return VariantBarcode.objects.create(
            variant=variant, barcode=barcode, is_primary=primary
        )

    def foreign(self, status, **kwargs):
        """کالای فروشگاه دیگر با یک واریانت پیش‌فرض. خروجی: (کالا، واریانت)."""
        product = make_product(
            store=self.other_store,
            created_by=self.other_owner,
            status=status,
            **kwargs,
        )
        return product, make_variant(product, name="Base", is_default=True)