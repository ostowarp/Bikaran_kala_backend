from django.urls import reverse

from apps.access.factories import add_member
from apps.catalog.factories import client_for, items, make_barcode
from apps.catalog.models import PriceHistory, PriceKind, StorePrice
from apps.pricing.models import Currency

from .base import CODE_A, MISSING_ID, Status
from .price_base import PriceTestBase


class PriceApiBase(PriceTestBase):
    def setUp(self):
        super().setUp()
        self.client = client_for(self.owner)

    def list_url(self):
        return reverse("store-product-list", args=[self.store.pk])

    def detail_url(self):
        return reverse(
            "store-product-detail", args=[self.store.pk, self.store_product.pk]
        )

    def price_url(self, kind="sale", store_product=None):
        target = store_product or self.store_product
        return reverse(
            "store-product-price", args=[self.store.pk, target.pk, kind]
        )

    def history_url(self, kind=None, store_product=None):
        target = store_product or self.store_product
        url = reverse(
            "store-product-price-history", args=[self.store.pk, target.pk]
        )
        return f"{url}?kind={kind}" if kind is not None else url

    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def send(self, kind="sale", client=None, store_product=None, **payload):
        return (client or self.client).put(
            self.price_url(kind, store_product), payload, format="json"
        )


class PriceUpdateApiTests(PriceApiBase):
    def test_put_sets_price_and_returns_item(self):
        response = self.send(amount="100", currency_id=self.whole.pk)
        self.assertEqual(response.status_code, 200)
        sale = response.data["prices"]["sale"]
        self.assertEqual(sale["amount"], "100")
        self.assertEqual(sale["currency"]["code"], "TW0")
        self.assertEqual(StorePrice.objects.count(), 1)

    def test_put_again_changes_price_and_adds_history(self):
        self.send(amount="100", currency_id=self.whole.pk)
        response = self.send(amount="120", currency_id=self.whole.pk)
        self.assertEqual(response.data["prices"]["sale"]["amount"], "120")
        self.assertEqual(StorePrice.objects.count(), 1)
        self.assertEqual(PriceHistory.objects.count(), 2)

    def test_put_accepts_number_amount(self):
        response = self.send(amount=10.5, currency_id=self.cents.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["prices"]["sale"]["amount"], "10.5")

    def test_put_unknown_currency_is_400(self):
        response = self.send(amount="100", currency_id=MISSING_ID)
        self.assertEqual(response.status_code, 400)

    def test_put_inactive_currency_is_400(self):
        off = Currency.objects.create(
            code="OFF", name="Off currency", decimal_places=2, is_active=False
        )
        response = self.send(amount="100", currency_id=off.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(StorePrice.objects.count(), 0)

    def test_put_zero_amount_is_400(self):
        response = self.send(amount="0", currency_id=self.whole.pk)
        self.assertEqual(response.status_code, 400)

    def test_put_unknown_kind_is_400(self):
        response = self.send(
            kind="retail", amount="100", currency_id=self.whole.pk
        )
        self.assertEqual(response.status_code, 400)

    def test_put_unknown_field_is_400(self):
        response = self.send(
            amount="100", currency_id=self.whole.pk, note="x"
        )
        self.assertEqual(response.status_code, 400)

    def test_put_without_currency_is_400(self):
        self.assertEqual(self.send(amount="100").status_code, 400)

    def test_put_without_amount_is_400(self):
        response = self.send(currency_id=self.whole.pk)
        self.assertEqual(response.status_code, 400)

    def test_put_for_other_store_product_is_404(self):
        _, variant = self.foreign(Status.APPROVED)
        theirs = self.offer(variant, store=self.other_store)
        response = self.send(
            store_product=theirs, amount="100", currency_id=self.whole.pk
        )
        self.assertEqual(response.status_code, 404)
        self.assertEqual(StorePrice.objects.count(), 0)

    def test_put_requires_price_permission(self):
        client = self.member_client("products.product.update")
        response = self.send(
            client=client, amount="100", currency_id=self.whole.pk
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(StorePrice.objects.count(), 0)

    def test_get_on_price_url_is_not_allowed(self):
        self.assertEqual(self.client.get(self.price_url()).status_code, 405)

    def test_put_by_non_member_is_404(self):
        response = self.send(
            client=client_for(self.other_owner),
            amount="100",
            currency_id=self.whole.pk,
        )
        self.assertEqual(response.status_code, 404)


class PriceVisibilityApiTests(PriceApiBase):
    def test_owner_sees_all_three_slots(self):
        prices = self.client.get(self.detail_url()).data["prices"]
        self.assertEqual(set(prices), {"purchase", "sale", "wholesale"})
        self.assertIsNone(prices["sale"])

    def test_viewer_does_not_see_purchase_price(self):
        self.put("80", kind=PriceKind.PURCHASE)
        self.put("100")
        viewer = self.member_client("products.product.view")
        prices = viewer.get(self.detail_url()).data["prices"]
        self.assertEqual(set(prices), {"sale", "wholesale"})
        self.assertEqual(prices["sale"]["amount"], "100")

    def test_viewer_list_hides_purchase_price(self):
        self.put("80", kind=PriceKind.PURCHASE)
        viewer = self.member_client("products.product.view")
        row = items(viewer.get(self.list_url()))[0]
        self.assertNotIn("purchase", row["prices"])

    def test_price_holder_sees_purchase_price(self):
        self.put("80", kind=PriceKind.PURCHASE)
        holder = self.member_client("products.product.price.update")
        prices = holder.get(self.detail_url()).data["prices"]
        self.assertEqual(prices["purchase"]["amount"], "80")

    def test_scan_hides_purchase_price_for_viewer(self):
        make_barcode(self.product, code=CODE_A)
        self.put("80", kind=PriceKind.PURCHASE)
        viewer = self.member_client("products.product.view")
        url = reverse("store-product-by-barcode", args=[self.store.pk])
        rows = items(viewer.get(f"{url}?code={CODE_A}"))
        self.assertEqual(len(rows), 1)
        self.assertNotIn("purchase", rows[0]["prices"])


class PriceHistoryApiTests(PriceApiBase):
    def test_history_lists_newest_first(self):
        self.put("100")
        self.put("120")
        rows = items(self.client.get(self.history_url()))
        self.assertEqual([row["new_amount"] for row in rows], ["120", "100"])
        self.assertEqual(rows[0]["old_amount"], "100")
        self.assertIsNone(rows[1]["old_amount"])

    def test_history_filters_by_kind(self):
        self.put("100")
        self.put("80", kind=PriceKind.PURCHASE)
        rows = items(self.client.get(self.history_url(kind="purchase")))
        self.assertEqual([row["kind"] for row in rows], ["purchase"])

    def test_history_unknown_kind_is_400(self):
        response = self.client.get(self.history_url(kind="retail"))
        self.assertEqual(response.status_code, 400)

    def test_history_hides_purchase_for_viewer(self):
        self.put("100")
        self.put("80", kind=PriceKind.PURCHASE)
        viewer = self.member_client("products.product.view")
        rows = items(viewer.get(self.history_url()))
        self.assertEqual([row["kind"] for row in rows], ["sale"])

    def test_history_purchase_kind_is_403_for_viewer(self):
        self.put("80", kind=PriceKind.PURCHASE)
        viewer = self.member_client("products.product.view")
        response = viewer.get(self.history_url(kind="purchase"))
        self.assertEqual(response.status_code, 403)

    def test_price_holder_sees_purchase_history(self):
        self.put("100")
        self.put("80", kind=PriceKind.PURCHASE)
        holder = self.member_client("products.product.price.update")
        rows = items(holder.get(self.history_url()))
        self.assertEqual(len(rows), 2)

    def test_history_of_other_store_product_is_404(self):
        _, variant = self.foreign(Status.APPROVED)
        theirs = self.offer(variant, store=self.other_store)
        response = self.client.get(self.history_url(store_product=theirs))
        self.assertEqual(response.status_code, 404)

    def test_history_row_shape(self):
        self.put("100")
        row = items(self.client.get(self.history_url()))[0]
        self.assertEqual(
            set(row),
            {
                "id", "kind", "old_amount", "old_currency", "new_amount",
                "new_currency", "changed_by", "created_at",
            },
        )
        self.assertIsNone(row["old_currency"])
        self.assertEqual(row["new_currency"]["code"], "TW0")
        self.assertEqual(row["changed_by"], self.owner.pk)

    def test_history_requires_view_permission(self):
        client = self.member_client("customers.customer.view")
        self.assertEqual(client.get(self.history_url()).status_code, 403)