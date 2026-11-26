from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member
from apps.catalog.factories import client_for, items, make_barcode
from apps.catalog.models import ProductVariant, StoreProduct

from .base import CODE_A, CODE_B, MISSING_ID, Status, StoreProductTestBase


def error_code(response):
    return response.data["error"]["code"]


class ApiTestBase(StoreProductTestBase):
    def setUp(self):
        super().setUp()
        self.client = client_for(self.owner)

    def list_url(self, store=None):
        return reverse("store-product-list", args=[(store or self.store).pk])

    def scan_url(self, code=None, store=None):
        url = reverse("store-product-by-barcode", args=[(store or self.store).pk])
        return f"{url}?code={code}" if code is not None else url

    def detail_url(self, store_product, store=None):
        return reverse(
            "store-product-detail",
            args=[(store or self.store).pk, store_product.pk],
        )

    def lookup_url(self, code=None, store=None):
        url = reverse("store-catalog-lookup", args=[(store or self.store).pk])
        return f"{url}?code={code}" if code is not None else url

    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def deactivate(self, variant):
        ProductVariant.objects.filter(pk=variant.pk).update(is_active=False)


class ListApiTests(ApiTestBase):
    def test_list_returns_only_own_store(self):
        mine = self.offer(self.red)
        _, variant = self.foreign(Status.APPROVED)
        self.offer(variant, store=self.other_store)
        response = self.client.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in items(response)], [mine.pk])

    def test_list_search_by_name(self):
        self.offer(self.red)
        found = self.client.get(self.list_url() + "?search=Zorbax")
        missing = self.client.get(self.list_url() + "?search=Nothingmatches")
        self.assertEqual(len(items(found)), 1)
        self.assertEqual(len(items(missing)), 0)

    def test_list_filter_is_active(self):
        self.offer(self.red)
        inactive = self.offer(self.blue, is_active=False)
        response = self.client.get(self.list_url() + "?is_active=false")
        self.assertEqual([row["id"] for row in items(response)], [inactive.pk])

    def test_list_invalid_is_active_is_400(self):
        response = self.client.get(self.list_url() + "?is_active=maybe")
        self.assertEqual(response.status_code, 400)

    def test_list_output_hides_creator_and_status(self):
        self.offer(self.red)
        row = items(self.client.get(self.list_url()))[0]
        self.assertNotIn("created_by", row)
        self.assertNotIn("store", row)
        self.assertNotIn("status", row["product"])
        self.assertNotIn("created_by_store_id", row["product"])
        self.assertEqual(row["variant"]["id"], self.red.pk)

    def test_list_requires_view_permission(self):
        client = self.member_client("customers.customer.view")
        self.assertEqual(client.get(self.list_url()).status_code, 403)

    def test_list_for_non_member_is_404(self):
        client = client_for(self.other_owner)
        self.assertEqual(client.get(self.list_url()).status_code, 404)

    def test_list_anonymous_is_rejected(self):
        response = APIClient().get(self.list_url())
        self.assertIn(response.status_code, (401, 403))


class AddApiTests(ApiTestBase):
    def post(self, **payload):
        return self.client.post(self.list_url(), payload, format="json")

    def test_add_visible_variant_is_201(self):
        response = self.post(variant_id=self.red.pk, sku="A-1")
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["sku"], "A-1")
        self.assertEqual(response.data["variant"]["id"], self.red.pk)
        self.assertEqual(StoreProduct.objects.filter(store=self.store).count(), 1)

    def test_add_response_hides_creator(self):
        response = self.post(variant_id=self.red.pk)
        self.assertNotIn("created_by", response.data)
        self.assertNotIn("status", response.data["product"])

    def test_add_duplicate_is_400(self):
        self.offer(self.red)
        response = self.post(variant_id=self.red.pk)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "catalog_validation_error")

    def test_add_duplicate_sku_is_400(self):
        self.offer(self.red, sku="X-1")
        response = self.post(variant_id=self.blue.pk, sku="X-1")
        self.assertEqual(response.status_code, 400)

    def test_add_hidden_draft_without_barcode_is_404(self):
        _, variant = self.foreign(Status.DRAFT)
        response = self.post(variant_id=variant.pk)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "catalog_item_not_found")
        self.assertEqual(StoreProduct.objects.filter(store=self.store).count(), 0)

    def test_add_hidden_draft_with_exact_barcode_is_201(self):
        product, variant = self.foreign(Status.DRAFT)
        make_barcode(product, code=CODE_A, created_by=self.other_owner)
        response = self.post(variant_id=variant.pk, barcode=CODE_A)
        self.assertEqual(response.status_code, 201)
        self.assertEqual(StoreProduct.objects.filter(store=self.store).count(), 1)

    def test_add_hidden_draft_with_wrong_barcode_is_404(self):
        product, variant = self.foreign(Status.DRAFT)
        make_barcode(product, code=CODE_A, created_by=self.other_owner)
        response = self.post(variant_id=variant.pk, barcode=CODE_B)
        self.assertEqual(response.status_code, 404)

    def test_add_with_malformed_barcode_is_400(self):
        response = self.post(variant_id=self.red.pk, barcode="abc")
        self.assertEqual(response.status_code, 400)

    def test_add_unknown_field_is_400(self):
        response = self.post(variant_id=self.red.pk, price=5)
        self.assertEqual(response.status_code, 400)

    def test_add_without_variant_id_is_400(self):
        response = self.post(sku="A-1")
        self.assertEqual(response.status_code, 400)

    def test_add_missing_variant_is_404(self):
        response = self.post(variant_id=MISSING_ID)
        self.assertEqual(response.status_code, 404)

    def test_add_inactive_variant_is_400(self):
        self.deactivate(self.blue)
        response = self.post(variant_id=self.blue.pk)
        self.assertEqual(response.status_code, 400)

    def test_add_requires_create_permission(self):
        client = self.member_client("products.product.view")
        response = client.post(
            self.list_url(), {"variant_id": self.red.pk}, format="json"
        )
        self.assertEqual(response.status_code, 403)


class ScanApiTests(ApiTestBase):
    def test_scan_finds_all_variants_of_free_barcode(self):
        make_barcode(self.product, code=CODE_A)
        red = self.offer(self.red)
        blue = self.offer(self.blue)
        response = self.client.get(self.scan_url(CODE_A))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {row["id"] for row in items(response)}, {red.pk, blue.pk}
        )

    def test_scan_linked_barcode_finds_only_linked_variant(self):
        barcode = make_barcode(self.product, code=CODE_A)
        self.link(self.red, barcode)
        self.offer(self.red)
        self.offer(self.blue)
        rows = items(self.client.get(self.scan_url(CODE_A)))
        self.assertEqual([row["variant"]["id"] for row in rows], [self.red.pk])

    def test_scan_not_in_store_is_empty_200(self):
        make_barcode(self.product, code=CODE_A)
        response = self.client.get(self.scan_url(CODE_A))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(items(response), [])

    def test_scan_does_not_return_other_store_items(self):
        product, variant = self.foreign(Status.APPROVED)
        make_barcode(product, code=CODE_A)
        self.offer(variant, store=self.other_store)
        response = self.client.get(self.scan_url(CODE_A))
        self.assertEqual(items(response), [])

    def test_scan_without_code_is_400(self):
        self.assertEqual(self.client.get(self.scan_url()).status_code, 400)

    def test_scan_with_malformed_code_is_400(self):
        self.assertEqual(self.client.get(self.scan_url("12")).status_code, 400)

    def test_scan_requires_view_permission(self):
        client = self.member_client("customers.customer.view")
        self.assertEqual(client.get(self.scan_url(CODE_A)).status_code, 403)


class LookupApiTests(ApiTestBase):
    def test_lookup_finds_draft_of_other_store(self):
        product, variant = self.foreign(Status.DRAFT, name="Quantix")
        make_barcode(product, code=CODE_A)
        response = self.client.get(self.lookup_url(CODE_A))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "Quantix")
        self.assertEqual(
            [row["id"] for row in response.data["variants"]], [variant.pk]
        )
        self.assertFalse(response.data["variants"][0]["already_added"])

    def test_lookup_output_has_only_basic_info(self):
        product, _ = self.foreign(Status.DRAFT)
        make_barcode(product, code=CODE_A)
        data = self.client.get(self.lookup_url(CODE_A)).data
        for hidden in ("id", "status", "created_by_store_id", "is_mine", "can_edit"):
            self.assertNotIn(hidden, data)

    def test_lookup_marks_already_added_variant(self):
        product, variant = self.foreign(Status.APPROVED)
        make_barcode(product, code=CODE_A)
        self.offer(variant)
        data = self.client.get(self.lookup_url(CODE_A)).data
        self.assertTrue(data["variants"][0]["already_added"])

    def test_lookup_unknown_code_is_404(self):
        response = self.client.get(self.lookup_url(CODE_A))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "catalog_item_not_found")

    def test_lookup_inactive_product_is_404(self):
        product, _ = self.foreign(Status.APPROVED, is_active=False)
        make_barcode(product, code=CODE_A)
        response = self.client.get(self.lookup_url(CODE_A))
        self.assertEqual(response.status_code, 404)

    def test_lookup_skips_inactive_variants(self):
        make_barcode(self.product, code=CODE_A)
        self.deactivate(self.blue)
        data = self.client.get(self.lookup_url(CODE_A)).data
        self.assertEqual([row["id"] for row in data["variants"]], [self.red.pk])

    def test_lookup_linked_barcode_returns_only_linked_variant(self):
        barcode = make_barcode(self.product, code=CODE_A)
        self.link(self.blue, barcode)
        data = self.client.get(self.lookup_url(CODE_A)).data
        self.assertEqual([row["id"] for row in data["variants"]], [self.blue.pk])

    def test_lookup_requires_create_permission(self):
        make_barcode(self.product, code=CODE_A)
        client = self.member_client("products.product.view")
        self.assertEqual(client.get(self.lookup_url(CODE_A)).status_code, 403)

    def test_lookup_creates_nothing(self):
        product, _ = self.foreign(Status.DRAFT)
        make_barcode(product, code=CODE_A)
        before = StoreProduct.objects.count()
        self.client.get(self.lookup_url(CODE_A))
        self.assertEqual(StoreProduct.objects.count(), before)

    def test_lookup_without_code_is_400(self):
        self.assertEqual(self.client.get(self.lookup_url()).status_code, 400)


class DetailApiTests(ApiTestBase):
    def test_detail_returns_item(self):
        store_product = self.offer(self.red, sku="A-1")
        response = self.client.get(self.detail_url(store_product))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], store_product.pk)
        self.assertEqual(response.data["sku"], "A-1")

    def test_detail_of_other_store_is_404(self):
        _, variant = self.foreign(Status.APPROVED)
        theirs = self.offer(variant, store=self.other_store)
        response = self.client.get(self.detail_url(theirs))
        self.assertEqual(response.status_code, 404)

    def test_patch_updates_sku_and_active(self):
        store_product = self.offer(self.red)
        response = self.client.patch(
            self.detail_url(store_product),
            {"sku": "B-2", "is_active": False},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        store_product.refresh_from_db()
        self.assertEqual(store_product.sku, "B-2")
        self.assertFalse(store_product.is_active)

    def test_patch_of_other_store_is_404(self):
        _, variant = self.foreign(Status.APPROVED)
        theirs = self.offer(variant, store=self.other_store)
        response = self.client.patch(
            self.detail_url(theirs), {"sku": "Z"}, format="json"
        )
        self.assertEqual(response.status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.sku, "")

    def test_patch_unknown_field_is_400(self):
        store_product = self.offer(self.red)
        response = self.client.patch(
            self.detail_url(store_product),
            {"variant": self.blue.pk},
            format="json",
        )
        self.assertEqual(response.status_code, 400)

    def test_patch_requires_update_permission(self):
        store_product = self.offer(self.red)
        client = self.member_client("products.product.view")
        response = client.patch(
            self.detail_url(store_product), {"sku": "Q"}, format="json"
        )
        self.assertEqual(response.status_code, 403)

    def test_patch_duplicate_sku_is_400(self):
        self.offer(self.red, sku="X-1")
        other = self.offer(self.blue)
        response = self.client.patch(
            self.detail_url(other), {"sku": "X-1"}, format="json"
        )
        self.assertEqual(response.status_code, 400)