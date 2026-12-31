"""Tests of preview_checkout: the price, the stock and the refusals."""
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store, make_user
from apps.catalog.models import CatalogProduct, ProductVariant, StoreProduct
from apps.inventory.models import StockItem
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.models import Invoice, InvoiceCounter, PlatformProfile
from apps.invoices.online import services
from apps.invoices.tests.sale_price_base import SalePriceBase
from apps.invoices.tests.test_services_online_shipping import set_shipping
from apps.sellers.models import Seller, SellerStatus
from apps.stores.models import Store, StoreStatus

ROW_WORD = "\u0631\u062f\u06cc\u0641"


class PreviewBase(SalePriceBase):
    """Active store with a warehouse, stock, a price and a buyer."""

    def setUp(self):
        super().setUp()
        PlatformProfile.objects.create(
            name="Bikaran",
            address="HQ Street",
            phone="02112345678",
            postal_code="1234567890",
        )
        set_shipping(default=40000)
        self.buyer = make_user()
        self.receiver = {
            "name": "Reza Ahmadi",
            "phone": "09121234567",
            "province": "Tehran",
            "city": "Tehran",
            "address": "Valiasr St 10",
            "postal_code": "1234567890",
        }
        self.activate(self.store)
        self.warehouse = make_warehouse(self.store)
        self.variant = self.offer()
        self.put(self.variant, 10)

    @staticmethod
    def activate(store):
        Store.objects.filter(pk=store.pk).update(status=StoreStatus.ACTIVE)
        Seller.objects.filter(pk=store.seller_id).update(
            status=SellerStatus.ACTIVE
        )

    def offer(self, store=None, owner=None, price="100000"):
        """A variant that the store sells online; price None: no price."""
        store = store or self.store
        variant = self.make_item(
            store=store, owner=owner, online_enabled=True
        )
        CatalogProduct.objects.filter(pk=variant.product_id).update(
            status=CatalogProduct.Status.APPROVED
        )
        if price is not None:
            self.set_price(variant, price, store=store)
        return variant

    def put(self, variant, quantity, warehouse=None, owner=None):
        return StockItem.objects.create(
            warehouse=warehouse or self.warehouse,
            variant=variant,
            owner=owner or self.store,
            quantity=quantity,
        )

    def other_seller(self):
        """A second active seller store with its owner and warehouse."""
        owner, store = make_store()
        self.activate(store)
        return owner, store, make_warehouse(store)

    def item_row(self, variant=None, store=None, quantity=1, **extra):
        return {
            "variant_id": (variant or self.variant).pk,
            "seller_store_id": (store or self.store).pk,
            "quantity": quantity,
            **extra,
        }

    def preview(self, rows):
        return services.preview_checkout(
            buyer=self.buyer, receiver=dict(self.receiver), rows=rows
        )

    def failures(self, rows):
        with self.assertRaises(ValidationError) as ctx:
            self.preview(rows)
        self.assertEqual(list(ctx.exception.detail), ["lines"])
        return [str(text) for text in ctx.exception.detail["lines"]]

    def assert_row(self, rows, number):
        """Exactly one error, and it belongs to this row."""
        texts = self.failures(rows)
        self.assertEqual(len(texts), 1)
        self.assertTrue(texts[0].startswith(f"{ROW_WORD} {number}:"))


class PreviewResultTests(PreviewBase):
    def test_price_comes_from_the_server(self):
        row = self.item_row(quantity=2, unit_price=1, discount_amount=99)
        lines, _totals = self.preview([row])
        line = lines[0]
        self.assertEqual(line.unit_price, 100000)
        self.assertEqual(line.discount_amount, 0)
        self.assertEqual(line.line_total, 200000)
        self.assertEqual(line.seller_store_id, self.store.pk)
        self.assertEqual(line.warehouse_id, self.warehouse.pk)
        self.assertIsNone(line.pk)

    def test_totals_have_the_shipping_fee(self):
        _lines, totals = self.preview([self.item_row(quantity=2)])
        self.assertEqual(
            totals,
            {
                "subtotal": 200000,
                "discount_total": 0,
                "coupon_discount_total": 0,
                "tax_total": 0,
                "shipping_total": 40000,
                "total": 240000,
            },
        )

    def test_each_seller_has_its_own_price_and_package(self):
        owner, other, other_wh = self.other_seller()
        second = self.offer(store=other, owner=owner, price="50000")
        self.put(second, 5, warehouse=other_wh, owner=other)
        rows = [self.item_row(), self.item_row(second, other, 2)]
        lines, totals = self.preview(rows)
        self.assertEqual([x.unit_price for x in lines], [100000, 50000])
        self.assertEqual(lines[1].warehouse_id, other_wh.pk)
        self.assertEqual(totals["subtotal"], 200000)
        self.assertEqual(totals["coupon_discount_total"], 0)
        self.assertEqual(totals["shipping_total"], 80000)
        self.assertEqual(totals["total"], 280000)

    def test_lines_keep_the_order_of_the_rows(self):
        owner, other, other_wh = self.other_seller()
        second = self.offer(store=other, owner=owner, price="50000")
        self.put(second, 5, warehouse=other_wh, owner=other)
        rows = [
            self.item_row(),
            self.item_row(second, other),
            self.item_row(quantity=3),
        ]
        lines, _totals = self.preview(rows)
        stores = [line.seller_store_id for line in lines]
        self.assertEqual(stores, [self.store.pk, other.pk, self.store.pk])
        self.assertEqual([x.quantity for x in lines], [1, 1, 3])

    def test_nothing_is_saved(self):
        self.preview([self.item_row(quantity=3)])
        self.assertEqual(Invoice.objects.count(), 0)
        self.assertEqual(InvoiceCounter.objects.count(), 0)
        item = StockItem.objects.get(variant=self.variant)
        self.assertEqual(item.quantity, 10)

    def test_central_warehouse_holds_the_goods(self):
        central = make_warehouse(None, name="Central")
        second = self.offer()
        self.put(second, 5, warehouse=central)
        lines, _totals = self.preview([self.item_row(second, quantity=2)])
        self.assertEqual(lines[0].warehouse_id, central.pk)

    def test_bad_receiver_is_rejected(self):
        self.receiver["phone"] = "123"
        with self.assertRaises(ValidationError):
            self.preview([self.item_row()])
        self.assertEqual(Invoice.objects.count(), 0)


class PreviewRefusalTests(PreviewBase):
    def test_variant_that_is_off(self):
        ProductVariant.objects.filter(pk=self.variant.pk).update(
            is_active=False
        )
        self.assert_row([self.item_row()], 1)

    def test_product_that_is_off(self):
        CatalogProduct.objects.filter(pk=self.variant.product_id).update(
            is_active=False
        )
        self.assert_row([self.item_row()], 1)

    def test_product_that_is_not_approved(self):
        CatalogProduct.objects.filter(pk=self.variant.product_id).update(
            status=CatalogProduct.Status.DRAFT
        )
        self.assert_row([self.item_row()], 1)

    def test_store_product_that_is_off(self):
        StoreProduct.objects.filter(variant=self.variant).update(
            is_active=False
        )
        self.assert_row([self.item_row()], 1)

    def test_store_product_that_is_not_online(self):
        StoreProduct.objects.filter(variant=self.variant).update(
            online_enabled=False
        )
        self.assert_row([self.item_row()], 1)

    def test_store_that_is_pending(self):
        Store.objects.filter(pk=self.store.pk).update(
            status=StoreStatus.PENDING
        )
        self.assert_row([self.item_row()], 1)

    def test_store_that_is_suspended(self):
        Store.objects.filter(pk=self.store.pk).update(
            status=StoreStatus.SUSPENDED
        )
        self.assert_row([self.item_row()], 1)

    def test_seller_that_is_suspended(self):
        Seller.objects.filter(pk=self.store.seller_id).update(
            status=SellerStatus.SUSPENDED
        )
        self.assert_row([self.item_row()], 1)

    def test_variant_that_does_not_exist(self):
        row = self.item_row()
        row["variant_id"] = 999999999
        self.assert_row([row], 1)

    def test_store_that_does_not_exist(self):
        row = self.item_row()
        row["seller_store_id"] = 999999999
        self.assert_row([row], 1)

    def test_store_that_does_not_sell_the_variant(self):
        _owner, other, _wh = self.other_seller()
        self.assert_row([self.item_row(store=other)], 1)

    def test_variant_without_a_price(self):
        bare = self.offer(price=None)
        self.assert_row([self.item_row(bare)], 1)

    def test_row_number_is_the_place_in_the_list(self):
        rows = [self.item_row(), self.item_row(), self.item_row()]
        rows[2]["variant_id"] = 999999999
        self.assert_row(rows, 3)

    def test_all_the_bad_rows_come_together(self):
        bare = self.offer(price=None)
        off = self.offer()
        StoreProduct.objects.filter(variant=off).update(
            online_enabled=False
        )
        texts = self.failures([self.item_row(bare), self.item_row(off)])
        prefixes = sorted(text.split(":")[0] for text in texts)
        self.assertEqual(prefixes, [f"{ROW_WORD} 1", f"{ROW_WORD} 2"])


class PreviewStockTests(PreviewBase):
    def test_not_enough_stock(self):
        self.assert_row([self.item_row(quantity=11)], 1)

    def test_all_the_stock_can_be_bought(self):
        lines, _totals = self.preview([self.item_row(quantity=10)])
        self.assertEqual(len(lines), 1)

    def test_same_variant_twice_shares_the_stock(self):
        rows = [self.item_row(quantity=6), self.item_row(quantity=6)]
        self.assert_row(rows, 2)

    def test_one_warehouse_must_hold_the_whole_quantity(self):
        second = self.offer()
        central = make_warehouse(None, name="Central")
        self.put(second, 6)
        self.put(second, 6, warehouse=central)
        self.assert_row([self.item_row(second, quantity=8)], 1)

    def test_stock_of_another_seller_is_not_counted(self):
        _owner, other, _wh = self.other_seller()
        second = self.offer()
        self.put(second, 10, owner=other)
        self.assert_row([self.item_row(second)], 1)

    def test_stock_in_a_closed_warehouse_is_not_counted(self):
        second = self.offer()
        closed = make_warehouse(self.store, name="Closed", is_active=False)
        self.put(second, 10, warehouse=closed)
        self.assert_row([self.item_row(second)], 1)