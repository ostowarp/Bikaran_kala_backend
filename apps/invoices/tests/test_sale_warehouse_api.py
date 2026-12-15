"""Sale API: the warehouse of each line."""
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.tests.sale_api_base import SaleApiBase, detail_url


class LineWarehouseApiTests(SaleApiBase):
    """The store has two warehouses: Own (self.variant) and Back."""

    def setUp(self):
        super().setUp()
        self.back = make_warehouse(self.store, name="Back")

    def goods_in_back(self, stock="5"):
        return self.make_sellable(stock=stock, warehouse=self.back)

    @staticmethod
    def places(data):
        return [
            (row["warehouse_id"], row["warehouse_name"])
            for row in data["lines"]
        ]

    def test_row_without_a_warehouse_gets_one(self):
        response = self.create()
        self.assertEqual(response.status_code, 201, response.data)
        self.assertIsNone(response.data["warehouse_id"])
        self.assertEqual(
            self.places(response.data), [(self.warehouse.pk, "Own")]
        )

    def test_null_warehouse_is_the_same_as_none(self):
        row = self.api_line(warehouse_id=None)
        response = self.create(body=self.payload([row]))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            self.places(response.data), [(self.warehouse.pk, "Own")]
        )

    def test_auto_row_goes_to_the_warehouse_with_stock(self):
        item = self.goods_in_back()
        row = self.api_line(item, "1")
        response = self.create(body=self.payload([row]))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            self.places(response.data), [(self.back.pk, "Back")]
        )
        self.assertEqual(self.stock_of(item, self.back), 4)

    def test_two_rows_from_two_warehouses(self):
        item = self.goods_in_back()
        rows = [
            self.api_line(self.variant, "2", warehouse_id=self.warehouse.pk),
            self.api_line(item, "3", warehouse_id=self.back.pk),
        ]
        response = self.create(body=self.payload(rows))
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(
            self.places(response.data),
            [(self.warehouse.pk, "Own"), (self.back.pk, "Back")],
        )
        self.assertEqual(self.stock_of(self.variant), 98)
        self.assertEqual(self.stock_of(item, self.back), 2)

    def test_short_stock_is_a_400_and_sells_nothing(self):
        item = self.make_sellable(stock="1")
        response = self.create(body=self.payload([self.api_line(item, "2")]))
        self.assertEqual(response.status_code, 400)
        self.assert_nothing_sold()
        self.assertEqual(self.stock_of(item), 1)

    def test_detail_shows_the_warehouse_of_each_row(self):
        item = self.goods_in_back()
        rows = [
            self.api_line(self.variant, "1"),
            self.api_line(item, "1", warehouse_id=self.back.pk),
        ]
        invoice_id = self.sell_via_api(lines=rows)
        response = client_for(self.seller).get(
            detail_url(self.store.pk, invoice_id)
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["warehouse_id"])
        self.assertEqual(
            self.places(response.data),
            [(self.warehouse.pk, "Own"), (self.back.pk, "Back")],
        )