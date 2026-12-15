"""Input and reference tests of the sale invoice create API (POST)."""
from apps.inventory.tests.stock.api_base import details
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.invoices.tests.sale_api_base import MISSING_ID, SaleApiBase
from apps.invoices.tests.sale_create_base import ROW_WORD
from apps.parties.tests.base import make_party


class InputBase(SaleApiBase):
    def assert_rejected(self, response, field):
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn(field, details(response))
        self.assert_nothing_sold()


class CreateInputTests(InputBase):
    def test_unit_price_is_rejected(self):
        body = self.payload([self.api_line(unit_price=1000)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_unknown_header_field_is_rejected(self):
        response = self.create(body=self.payload(foo=1))
        self.assert_rejected(response, "foo")

    def test_unknown_line_field_is_rejected(self):
        body = self.payload([self.api_line(foo=1)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_issued_at_is_rejected(self):
        body = self.payload(issued_at="2026-01-01T10:00:00Z")
        self.assert_rejected(self.create(body=body), "issued_at")

    def test_zero_lines_are_rejected(self):
        response = self.create(body=self.payload(lines=[]))
        self.assert_rejected(response, "lines")

    def test_more_than_500_lines_are_rejected(self):
        lines = [self.api_line(quantity="1")] * 501
        response = self.create(body=self.payload(lines=lines))
        self.assert_rejected(response, "lines")

    def test_header_warehouse_is_rejected(self):
        body = self.payload(warehouse_id=self.warehouse.pk)
        self.assert_rejected(self.create(body=body), "warehouse_id")

    def test_missing_lines_are_rejected(self):
        body = self.payload()
        del body["lines"]
        self.assert_rejected(self.create(body=body), "lines")

    def test_missing_quantity_is_rejected(self):
        line = self.api_line()
        del line["quantity"]
        self.assert_rejected(self.create(body=self.payload([line])), "lines")

    def test_boolean_quantity_is_rejected(self):
        body = self.payload([self.api_line(quantity=True)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_text_quantity_is_rejected(self):
        body = self.payload([self.api_line(quantity="abc")])
        self.assert_rejected(self.create(body=body), "lines")

    def test_null_note_is_rejected(self):
        response = self.create(body=self.payload(note=None))
        self.assert_rejected(response, "note")

    def test_too_long_note_is_rejected(self):
        response = self.create(body=self.payload(note="x" * 1001))
        self.assertEqual(response.status_code, 400, response.data)
        self.assert_nothing_sold()


class CreateReferenceTests(InputBase):
    def test_missing_warehouse_gives_400(self):
        row = self.api_line(warehouse_id=MISSING_ID)
        body = self.payload([row])
        self.assert_rejected(self.create(body=body), "lines")

    def test_central_warehouse_gives_400(self):
        central = make_warehouse(None, name="CentralSale")
        row = self.api_line(warehouse_id=central.pk)
        body = self.payload([row])
        self.assert_rejected(self.create(body=body), "lines")

    def test_warehouse_of_another_store_gives_400(self):
        row = self.api_line(warehouse_id=self.other_warehouse.pk)
        body = self.payload([row])
        self.assert_rejected(self.create(body=body), "lines")

    def test_inactive_warehouse_gives_400(self):
        self.warehouse.is_active = False
        self.warehouse.save()
        row = self.api_line(warehouse_id=self.warehouse.pk)
        response = self.create(body=self.payload([row]))
        self.assertEqual(response.status_code, 400, response.data)
        self.assert_nothing_sold()

    def test_missing_customer_gives_400(self):
        body = self.payload(party_id=MISSING_ID)
        self.assert_rejected(self.create(body=body), "party_id")

    def test_supplier_only_party_gives_400(self):
        supplier = make_party(
            self.store, name="Sup", is_customer=False, is_supplier=True
        )
        body = self.payload(party_id=supplier.pk)
        self.assert_rejected(self.create(body=body), "party_id")

    def test_customer_of_another_store_gives_400(self):
        foreign = make_party(self.other_store, name="Foreign")
        body = self.payload(party_id=foreign.pk)
        self.assert_rejected(self.create(body=body), "party_id")

    def test_inactive_customer_gives_400(self):
        old = make_party(self.store, name="Old", is_active=False)
        response = self.create(body=self.payload(party_id=old.pk))
        self.assertEqual(response.status_code, 400, response.data)
        self.assertTrue({"party", "party_id"} & set(details(response)))
        self.assert_nothing_sold()

    def test_missing_variant_gives_400(self):
        body = self.payload([self.api_line(variant_id=MISSING_ID)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_variant_of_another_store_gives_400(self):
        body = self.payload([self.api_line(self.other_variant)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_variant_without_sale_price_gives_400(self):
        unpriced = self.make_sellable(price=None, stock="10")
        body = self.payload([self.api_line(unpriced)])
        self.assert_rejected(self.create(body=body), "lines")

    def test_bad_row_is_named_by_its_number(self):
        bad = self.api_line(variant_id=MISSING_ID)
        response = self.create(body=self.payload([self.api_line(), bad]))
        self.assert_rejected(response, "lines")
        first = str(details(response)["lines"][0])
        self.assertTrue(first.startswith(ROW_WORD + " 2"), first)