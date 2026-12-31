from django.urls import reverse

from apps.access.factories import add_member, make_store
from apps.catalog.factories import client_for, make_product, make_variant
from apps.catalog.models import CatalogProduct, StoreCategory, StoreProduct
from apps.catalog.products.seller_views import VIEW_PERMISSION
from apps.catalog.store_products.views import PRICE_PERMISSION
from apps.discounts.models import Coupon

from .base import DiscountTestBase


class DiscountApiBase(DiscountTestBase):
    def setUp(self):
        super().setUp()
        self.client = client_for(self.owner)
        self.other_owner, self.other_store = make_store()
        other_product = make_product(
            store=self.other_store,
            created_by=self.other_owner,
            name="Other Item",
            status=CatalogProduct.Status.APPROVED,
        )
        other_variant = make_variant(other_product, name="Base", is_default=True)
        self.foreign_offer = StoreProduct.objects.create(
            store=self.other_store,
            variant=other_variant,
            created_by=self.other_owner,
        )
        self.foreign_shelf = StoreCategory.objects.create(
            store=self.other_store, name="Other shelf"
        )

    def list_url(self, query=""):
        url = reverse("store-discount-list", args=[self.store.pk])
        return f"{url}?{query}" if query else url

    def detail_url(self, discount, store=None):
        store = store or self.store
        return reverse("store-discount-detail", args=[store.pk, discount.pk])

    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def view_member(self):
        """عضوی که فقط می‌تواند ببیند."""
        return self.member_client(VIEW_PERMISSION)

    def price_member(self):
        """عضوی که می‌تواند تخفیف بسازد و تغییر دهد."""
        return self.member_client(VIEW_PERMISSION, PRICE_PERMISSION)


class CouponApiTestBase(DiscountTestBase):
    def setUp(self):
        super().setUp()
        Coupon.objects.all().delete()  # Clean up any leftover coupons
        self.client = client_for(self.owner)
        self.other_owner, self.other_store = make_store()

    def list_url(self, query=""):
        url = reverse("store-coupon-list", args=[self.store.pk])
        return f"{url}?{query}" if query else url

    def detail_url(self, coupon_id):
        return reverse("store-coupon-detail", args=[self.store.pk, coupon_id])

    def _get(self, url, user=...):
        if user is ...:
            # default: use owner
            client = client_for(self.owner)
        elif user is None:
            # anonymous
            from rest_framework.test import APIClient
            client = APIClient()
        else:
            client = client_for(user)
        return client.get(url)

    def get(self, url, params=None, user=...):
        if params:
            from urllib.parse import urlencode
            url = f"{url}?{urlencode(params)}"
        return self._get(url, user)

    def post(self, url, data, user=None):
        client = client_for(user) if user else client_for(self.owner)
        return client.post(url, data, format="json")

    def patch(self, url, data, user=None):
        client = client_for(user) if user else client_for(self.owner)
        return client.patch(url, data, format="json")

    def delete(self, url, user=None):
        client = client_for(user) if user else client_for(self.owner)
        return client.delete(url)

    def coupon(self, **values):
        from apps.discounts.models import Coupon
        values.setdefault("scope", Coupon.Scope.STORE)
        values.setdefault("store", self.store)
        values.setdefault("created_by", self.owner)
        values.setdefault("code", "TEST10")
        values.setdefault("target_type", Coupon.Target.ORDER)
        values.setdefault("discount_type", Coupon.DiscountType.PERCENT)
        values.setdefault("percent", 10)
        values.setdefault("is_active", True)
        return Coupon.objects.create(**values)