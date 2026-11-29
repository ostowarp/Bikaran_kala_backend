from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member
from apps.catalog.factories import client_for, items, make_category
from apps.catalog.models import PriceKind, StoreProduct
from apps.catalog.store_products import price_services
from apps.pricing.factories import make_currency
from apps.stores.models import Store, StoreStatus

from .base import Status, StoreProductTestBase


class OnlineEnabledApiTests(StoreProductTestBase):
    def setUp(self):
        super().setUp()
        self.store.status = StoreStatus.ACTIVE
        self.store.save(update_fields=["status"])
        self.client = client_for(self.owner)
        self.item = self.offer(self.red)
        self.category = make_category()
        self.product.category = self.category
        self.product.save(update_fields=["category"])

    def list_url(self):
        return reverse("store-product-list", args=[self.store.pk])

    def detail_url(self):
        return reverse("store-product-detail", args=[self.store.pk, self.item.pk])

    def patch(self, client=None, **payload):
        return (client or self.client).patch(
            self.detail_url(), payload, format="json"
        )

    def give_sale_price(self):
        price_services.set_price(
            actor=self.owner,
            store=self.store,
            store_product=self.item,
            kind=PriceKind.SALE,
            amount="100",
            currency=make_currency(),
        )

    def mark_online(self):
        self.item.online_enabled = True
        self.item.save(update_fields=["online_enabled"])

    def assert_still_offline(self):
        self.item.refresh_from_db()
        self.assertFalse(self.item.online_enabled)

    def test_patch_enables_online_and_returns_flag(self):
        self.give_sale_price()
        response = self.patch(online_enabled=True)
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.data["online_enabled"], True)
        self.item.refresh_from_db()
        self.assertTrue(self.item.online_enabled)

    def test_patch_disables_online(self):
        self.mark_online()
        response = self.patch(online_enabled=False)
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.data["online_enabled"], False)
        self.assert_still_offline()

    def test_flag_is_off_by_default_in_detail_and_list(self):
        detail = self.client.get(self.detail_url())
        self.assertEqual(detail.status_code, 200)
        self.assertIs(detail.data["online_enabled"], False)
        listing = self.client.get(self.list_url())
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([row["online_enabled"] for row in items(listing)], [False])

    def test_patch_without_sale_price_is_400(self):
        response = self.patch(online_enabled=True)
        self.assertEqual(response.status_code, 400)
        self.assert_still_offline()

    def test_patch_on_store_that_is_not_active_is_400(self):
        self.give_sale_price()
        for status in (StoreStatus.PENDING, StoreStatus.SUSPENDED):
            with self.subTest(status=status):
                Store.objects.filter(pk=self.store.pk).update(status=status)
                response = self.patch(online_enabled=True)
                self.assertEqual(response.status_code, 400)
                self.assert_still_offline()

    def test_patch_for_unapproved_catalog_product_is_400(self):
        self.give_sale_price()
        self.product.status = Status.DRAFT
        self.product.save(update_fields=["status"])
        response = self.patch(online_enabled=True)
        self.assertEqual(response.status_code, 400)
        self.assert_still_offline()

    def test_patch_deactivate_and_enable_together_is_400(self):
        self.give_sale_price()
        response = self.patch(is_active=False, online_enabled=True)
        self.assertEqual(response.status_code, 400)
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_active)
        self.assertFalse(self.item.online_enabled)

    def test_patch_rejects_non_bool_value(self):
        self.give_sale_price()
        for value in ("abc", None):
            with self.subTest(value=value):
                response = self.patch(online_enabled=value)
                self.assertEqual(response.status_code, 400)
                self.assert_still_offline()

    def test_view_only_member_gets_403(self):
        self.give_sale_price()
        user, _membership = add_member(self.store, ["products.product.view"])
        response = self.patch(client_for(user), online_enabled=True)
        self.assertEqual(response.status_code, 403)
        self.assert_still_offline()

    def test_member_with_update_permission_can_enable(self):
        self.give_sale_price()
        user, _membership = add_member(self.store, ["products.product.update"])
        response = self.patch(client_for(user), online_enabled=True)
        self.assertEqual(response.status_code, 200)
        self.item.refresh_from_db()
        self.assertTrue(self.item.online_enabled)

    def test_member_of_another_store_gets_404(self):
        self.give_sale_price()
        response = self.patch(client_for(self.other_owner), online_enabled=True)
        self.assertEqual(response.status_code, 404)
        self.assert_still_offline()

    def test_anonymous_gets_401(self):
        response = APIClient().patch(
            self.detail_url(), {"online_enabled": True}, format="json"
        )
        self.assertEqual(response.status_code, 401)

    def test_post_with_online_enabled_is_400(self):
        response = self.client.post(
            self.list_url(),
            {"variant_id": self.blue.pk, "online_enabled": True},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            StoreProduct.objects.filter(store=self.store, variant=self.blue).exists()
        )

    def test_updating_sku_keeps_online_flag(self):
        self.mark_online()
        response = self.patch(sku="SKU-1")
        self.assertEqual(response.status_code, 200)
        self.assertIs(response.data["online_enabled"], True)

    def test_patch_for_product_without_category_is_400(self):
        self.give_sale_price()
        self.product.category = None
        self.product.save(update_fields=["category"])
        response = self.patch(online_enabled=True)
        self.assertEqual(response.status_code, 400)
        self.assert_still_offline()