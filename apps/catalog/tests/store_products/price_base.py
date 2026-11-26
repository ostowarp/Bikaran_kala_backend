from apps.catalog.models import PriceKind
from apps.catalog.store_products.price_services import set_price
from apps.pricing.models import Currency

from .base import StoreProductTestBase


class PriceTestBase(StoreProductTestBase):
    def setUp(self):
        super().setUp()
        self.store_product = self.offer(self.red)
        # ارز بدون اعشار (مثل ریال) و ارز با ۲ رقم اعشار
        self.whole = Currency.objects.create(
            code="TW0", name="Whole currency", decimal_places=0
        )
        self.cents = Currency.objects.create(
            code="TW2", name="Cents currency", decimal_places=2
        )

    def put(self, amount="100", kind=PriceKind.SALE, currency=None, **overrides):
        values = {
            "actor": self.owner,
            "store": self.store,
            "store_product": self.store_product,
            "kind": kind,
            "amount": amount,
            "currency": currency or self.whole,
        }
        values.update(overrides)
        return set_price(**values)