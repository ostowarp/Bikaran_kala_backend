from apps.access.factories import make_store
from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.factories import make_barcode, make_product, make_variant
from apps.catalog.products.selectors import get_product_for_store
from apps.catalog.store_products import selectors

from .base import CODE_A, CODE_B, MISSING_ID, Status, StoreProductTestBase


class ListStoreProductsTests(StoreProductTestBase):
    def test_returns_only_own_store_offers(self):
        mine = self.offer(self.red)
        self.offer(self.red, store=self.other_store)
        result = selectors.list_store_products(self.store)
        self.assertEqual(list(result), [mine])

    def test_filters_by_is_active(self):
        active = self.offer(self.red)
        inactive = self.offer(self.blue, is_active=False)
        on = selectors.list_store_products(self.store, is_active=True)
        off = selectors.list_store_products(self.store, is_active=False)
        self.assertEqual(list(on), [active])
        self.assertEqual(list(off), [inactive])

    def test_search_by_product_name(self):
        mine = self.offer(self.red)
        other = make_product(store=self.store, created_by=self.owner, name="Qwerty")
        self.offer(make_variant(other, is_default=True))
        result = selectors.list_store_products(self.store, search="zorbax")
        self.assertEqual(list(result), [mine])

    def test_search_by_sku(self):
        first = self.offer(self.red, sku="k77x")
        self.offer(self.blue, sku="k88x")
        result = selectors.list_store_products(self.store, search="k77x")
        self.assertEqual(list(result), [first])

    def test_search_by_variant_name(self):
        self.offer(self.red)
        blue = self.offer(self.blue)
        result = selectors.list_store_products(self.store, search="blue")
        self.assertEqual(list(result), [blue])

    def test_numeric_search_matches_variant_barcode(self):
        self.link(self.red, make_barcode(self.product, code=CODE_A))
        red = self.offer(self.red)
        self.offer(self.blue)
        result = selectors.list_store_products(self.store, search=CODE_A)
        self.assertEqual(list(result), [red])


class FindByBarcodeTests(StoreProductTestBase):
    def ids(self, code, store=None):
        result = selectors.find_store_products_by_barcode(store or self.store, code)
        return {item.variant_id for item in result}

    def test_variant_barcode_returns_only_that_variant(self):
        self.link(self.red, make_barcode(self.product, code=CODE_A), primary=True)
        self.offer(self.red)
        self.offer(self.blue)
        self.assertEqual(self.ids(CODE_A), {self.red.pk})

    def test_shared_barcode_returns_every_linked_variant(self):
        barcode = make_barcode(self.product, code=CODE_A)
        self.link(self.red, barcode, primary=True)
        self.link(self.blue, barcode)
        self.offer(self.red)
        self.offer(self.blue)
        self.assertEqual(self.ids(CODE_A), {self.red.pk, self.blue.pk})

    def test_unlinked_product_barcode_returns_all_offers_of_product(self):
        make_barcode(self.product, code=CODE_A)
        self.offer(self.red)
        self.offer(self.blue)
        self.assertEqual(self.ids(CODE_A), {self.red.pk, self.blue.pk})

    def test_other_store_offer_is_not_returned(self):
        self.link(self.red, make_barcode(self.product, code=CODE_A), primary=True)
        self.offer(self.red, store=self.other_store)
        self.assertEqual(self.ids(CODE_A), set())

    def test_unknown_barcode_returns_nothing(self):
        self.offer(self.red)
        self.assertEqual(self.ids(CODE_B), set())


class GetStoreProductTests(StoreProductTestBase):
    def test_returns_own_offer(self):
        mine = self.offer(self.red)
        found = selectors.get_store_product(self.store, mine.pk)
        self.assertEqual(found.pk, mine.pk)

    def test_other_store_offer_is_not_found(self):
        theirs = self.offer(self.red, store=self.other_store)
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_store_product(self.store, theirs.pk)

    def test_unknown_id_is_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_store_product(self.store, MISSING_ID)


class AddableVariantTests(StoreProductTestBase):
    def test_own_variant_is_addable(self):
        found = selectors.get_addable_variant(self.store, self.red.pk)
        self.assertEqual(found.pk, self.red.pk)

    def test_approved_variant_of_other_store_is_addable(self):
        _product, variant = self.foreign(Status.APPROVED)
        found = selectors.get_addable_variant(self.store, variant.pk)
        self.assertEqual(found.pk, variant.pk)

    def test_other_store_draft_is_hidden_without_barcode(self):
        _product, variant = self.foreign(Status.DRAFT)
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_addable_variant(self.store, variant.pk)

    def test_other_store_draft_is_addable_with_its_exact_barcode(self):
        product, variant = self.foreign(Status.DRAFT)
        make_barcode(product, code=CODE_A)
        found = selectors.get_addable_variant(self.store, variant.pk, code=CODE_A)
        self.assertEqual(found.pk, variant.pk)

    def test_barcode_of_another_product_does_not_help(self):
        _product, variant = self.foreign(Status.DRAFT)
        make_barcode(self.product, code=CODE_A)
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_addable_variant(self.store, variant.pk, code=CODE_A)

    def test_unknown_variant_is_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_addable_variant(self.store, MISSING_ID)


class VisibilityAfterOfferTests(StoreProductTestBase):
    def test_other_store_draft_is_invisible_before_offer(self):
        product, _variant = self.foreign(Status.DRAFT)
        with self.assertRaises(CatalogItemNotFoundError):
            get_product_for_store(self.store, product.pk)

    def test_offer_makes_the_product_visible(self):
        product, variant = self.foreign(Status.DRAFT)
        self.offer(variant)
        found = get_product_for_store(self.store, product.pk)
        self.assertEqual(found.pk, product.pk)

    def test_offer_does_not_make_product_visible_to_third_store(self):
        product, variant = self.foreign(Status.DRAFT)
        self.offer(variant)
        _third_owner, third_store = make_store()
        with self.assertRaises(CatalogItemNotFoundError):
            get_product_for_store(third_store, product.pk)