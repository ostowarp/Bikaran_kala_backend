"""Multi-line tests of the purchase invoice create API (P21 gap)."""
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import StoreProduct
from apps.inventory.tests.stock.api_base import details
from apps.invoices.tests.purchase_api_base import PurchaseApiBase

MISSING_ID = 999999999
ROW_WORD = "\u0631\u062f\u06cc\u0641"


class MultiLinePurchaseTests(PurchaseApiBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        second_product = make_product(
            created_by=cls.owner, store=cls.store, name="Gadget"
        )
        cls.second_variant = make_variant(second_product, name="Medium")
        StoreProduct.objects.create(
            store=cls.store,
            variant=cls.second_variant,
            created_by=cls.owner,
        )

    def test_two_different_variants_create_two_lines(self):
        lines = [
            {
                "variant_id": self.variant.pk,
                "quantity": "2",
                "unit_price": 100000,
            },
            {
                "variant_id": self.second_variant.pk,
                "quantity": "3",
                "unit_price": 200000,
                "discount_amount": 50000,
            },
        ]
        response = self.create(body=self.body(lines=lines))
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data
        self.assertEqual(data["subtotal"], 800000)
        self.assertEqual(data["discount_total"], 50000)
        self.assertEqual(data["total"], 750000)
        out_lines = data["lines"]
        self.assertEqual(len(out_lines), 2)
        self.assertEqual(out_lines[0]["position"], 1)
        self.assertEqual(out_lines[0]["variant_id"], self.variant.pk)
        self.assertEqual(out_lines[1]["position"], 2)
        self.assertEqual(out_lines[1]["variant_id"], self.second_variant.pk)

    def test_two_valid_lines_and_missing_third_names_row_three(self):
        lines = [
            {
                "variant_id": self.variant.pk,
                "quantity": "1",
                "unit_price": 100000,
            },
            {
                "variant_id": self.second_variant.pk,
                "quantity": "2",
                "unit_price": 150000,
            },
            {
                "variant_id": MISSING_ID,
                "quantity": "1",
                "unit_price": 50000,
            },
        ]
        response = self.create(body=self.body(lines=lines))
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn("lines", details(response))
        first = str(details(response)["lines"][0])
        self.assertTrue(first.startswith(ROW_WORD + " 3"), first)