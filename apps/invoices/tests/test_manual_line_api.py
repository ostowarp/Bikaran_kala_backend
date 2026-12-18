"""API tests of a sale line without a variant (a service)."""
from decimal import Decimal

from apps.inventory.models import StockMovement
from apps.inventory.tests.stock.api_base import details
from apps.inventory.tests.warehouses.api_base import client_for
from apps.invoices.tests.sale_api_base import (
    INVOICE_KEYS,
    LINE_KEYS,
    SaleApiBase,
    detail_url,
)


def manual(**extra):
    row = {"name": "Repair", "quantity": "1", "unit_price": 50000}
    row.update(extra)
    return row


class ManualApiBase(SaleApiBase):
    def assert_rejected(self, response, field):
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(field, details(response))
        self.assert_nothing_sold()

    def sell_manual(self, user=None):
        return self.create(user, self.payload([manual()]))


class CreateManualTests(ManualApiBase):
    def test_service_only_sale(self):
        body = self.payload([manual(unit_name="hour")])
        response = self.create(body=body)
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data
        self.assertEqual(set(data), INVOICE_KEYS)
        self.assertEqual(data["total"], 50000)
        self.assertEqual(data["subtotal"], 50000)
        self.assertEqual(data["discount_total"], 0)
        self.assertEqual(data["tax_total"], 0)
        self.assertEqual(len(data["lines"]), 1)
        line = data["lines"][0]
        self.assertEqual(set(line), LINE_KEYS)
        self.assertEqual(line["position"], 1)
        self.assertIsNone(line["variant_id"])
        self.assertIsNone(line["warehouse_id"])
        self.assertEqual(line["product_name"], "Repair")
        self.assertEqual(line["unit_name"], "hour")
        self.assertEqual(line["unit_price"], 50000)
        self.assertEqual(line["line_total"], 50000)
        self.assertEqual(Decimal(str(line["quantity"])), Decimal("1"))

    def test_no_stock_is_touched(self):
        before = StockMovement.objects.count()
        self.assertEqual(self.sell_manual().status_code, 201)
        self.assertEqual(StockMovement.objects.count(), before)
        self.assertEqual(self.stock_of(self.variant), Decimal("100"))

    def test_service_with_a_catalog_line(self):
        body = self.payload([self.api_line(quantity="2"), manual()])
        response = self.create(body=body)
        self.assertEqual(response.status_code, 201, response.data)
        lines = response.data["lines"]
        self.assertEqual([row["position"] for row in lines], [1, 2])
        self.assertEqual(lines[0]["variant_id"], self.variant.pk)
        self.assertIsNone(lines[1]["variant_id"])
        total = sum(row["line_total"] for row in lines)
        self.assertEqual(response.data["total"], total)
        self.assertEqual(self.stock_of(self.variant), Decimal("98"))

    def rows(self):
        no_price = manual()
        del no_price["unit_price"]
        no_quantity = manual()
        del no_quantity["quantity"]
        return {
            "both": manual(variant_id=self.variant.pk),
            "neither": {"quantity": "1", "unit_price": 1000},
            "discount": manual(discount_amount=100),
            "warehouse": manual(warehouse_id=self.warehouse.pk),
            "no_price": no_price,
            "no_quantity": no_quantity,
            "unknown": manual(foo=1),
            "catalog_price": self.api_line(unit_price=1000),
            "catalog_unit": self.api_line(unit_name="kg"),
            "catalog_tax": self.api_line(tax_percent="5"),
        }

    def test_bad_rows_are_rejected(self):
        for label, row in self.rows().items():
            with self.subTest(row=label):
                response = self.create(body=self.payload([row]))
                self.assert_rejected(response, "lines")

    def test_users_without_create_permission_get_403(self):
        for user in (self.viewer, self.no_perms):
            with self.subTest(user=user.pk):
                self.assertEqual(self.sell_manual(user).status_code, 403)
        self.assert_nothing_sold()

    def test_outsider_gets_404(self):
        self.assertEqual(self.sell_manual(self.outsider).status_code, 404)
        self.assert_nothing_sold()


class ReadManualTests(ManualApiBase):
    def test_detail_shows_the_line(self):
        created = self.sell_manual().data["id"]
        client = client_for(self.viewer)
        response = client.get(detail_url(self.store.pk, created))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data), INVOICE_KEYS)
        line = response.data["lines"][0]
        self.assertEqual(set(line), LINE_KEYS)
        self.assertIsNone(line["variant_id"])
        self.assertEqual(line["product_name"], "Repair")