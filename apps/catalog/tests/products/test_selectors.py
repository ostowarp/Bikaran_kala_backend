from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.factories import (
    make_barcode,
    make_brand,
    make_category,
    make_product,
)
from apps.catalog.models import CatalogProduct
from apps.catalog.products.selectors import (
    find_product_by_barcode,
    find_visible_by_barcode,
    get_product_for_admin,
    get_product_for_store,
    list_products_for_admin,
    list_products_for_store,
)

DRAFT = CatalogProduct.Status.DRAFT
PENDING = CatalogProduct.Status.PENDING
APPROVED = CatalogProduct.Status.APPROVED
REJECTED = CatalogProduct.Status.REJECTED


def ids(queryset):
    return {product.pk for product in queryset}


class SelectorTestCase(TestCase):
    def setUp(self):
        _owner_a, self.store_a = make_store()
        _owner_b, self.store_b = make_store()


class StoreListVisibilityTests(SelectorTestCase):
    def test_own_products_visible_with_any_status(self):
        draft = make_product(store=self.store_a, status=DRAFT)
        pending = make_product(store=self.store_a, status=PENDING)
        rejected = make_product(store=self.store_a, status=REJECTED)
        inactive = make_product(store=self.store_a, status=APPROVED, is_active=False)
        result = ids(list_products_for_store(self.store_a))
        self.assertEqual(
            result, {draft.pk, pending.pk, rejected.pk, inactive.pk}
        )

    def test_other_store_unpublished_products_hidden(self):
        make_product(store=self.store_b, status=DRAFT)
        make_product(store=self.store_b, status=PENDING)
        make_product(store=self.store_b, status=REJECTED)
        self.assertEqual(ids(list_products_for_store(self.store_a)), set())

    def test_other_store_approved_active_visible(self):
        product = make_product(store=self.store_b, status=APPROVED)
        self.assertEqual(ids(list_products_for_store(self.store_a)), {product.pk})

    def test_other_store_approved_inactive_hidden(self):
        make_product(store=self.store_b, status=APPROVED, is_active=False)
        self.assertEqual(ids(list_products_for_store(self.store_a)), set())

    def test_admin_draft_hidden_but_admin_approved_visible(self):
        make_product(store=None, status=DRAFT)
        approved = make_product(store=None, status=APPROVED)
        self.assertEqual(ids(list_products_for_store(self.store_a)), {approved.pk})


class StoreGetTests(SelectorTestCase):
    def test_own_draft_is_found(self):
        product = make_product(store=self.store_a, status=DRAFT)
        found = get_product_for_store(self.store_a, product.pk)
        self.assertEqual(found.pk, product.pk)

    def test_other_store_draft_is_not_found(self):
        product = make_product(store=self.store_b, status=DRAFT)
        with self.assertRaises(CatalogItemNotFoundError):
            get_product_for_store(self.store_a, product.pk)

    def test_other_store_approved_active_is_found(self):
        product = make_product(store=self.store_b, status=APPROVED)
        found = get_product_for_store(self.store_a, product.pk)
        self.assertEqual(found.pk, product.pk)


class AdminSelectorTests(SelectorTestCase):
    def test_admin_list_has_everything(self):
        first = make_product(store=self.store_a, status=DRAFT)
        second = make_product(store=self.store_b, status=PENDING)
        third = make_product(store=None, status=DRAFT)
        fourth = make_product(store=None, status=APPROVED, is_active=False)
        self.assertEqual(
            ids(list_products_for_admin()),
            {first.pk, second.pk, third.pk, fourth.pk},
        )

    def test_get_product_for_admin_finds_any_product(self):
        product = make_product(store=self.store_b, status=DRAFT)
        self.assertEqual(get_product_for_admin(product.pk).pk, product.pk)

    def test_get_product_for_admin_unknown_id_not_found(self):
        with self.assertRaises(CatalogItemNotFoundError):
            get_product_for_admin(999999)


class FilterTests(SelectorTestCase):
    def test_status_filter(self):
        make_product(status=DRAFT)
        approved = make_product(status=APPROVED)
        self.assertEqual(
            ids(list_products_for_admin(status="approved")), {approved.pk}
        )

    def test_brand_and_category_filters(self):
        brand_one, brand_two = make_brand(), make_brand()
        cat_one, cat_two = make_category(), make_category()
        first = make_product(brand=brand_one, category=cat_one)
        second = make_product(brand=brand_two, category=cat_two)
        self.assertEqual(
            ids(list_products_for_admin(brand_id=brand_one.pk)), {first.pk}
        )
        self.assertEqual(
            ids(list_products_for_admin(category_id=cat_two.pk)), {second.pk}
        )

    def test_is_active_filter(self):
        active = make_product(is_active=True)
        make_product(is_active=False)
        self.assertEqual(ids(list_products_for_admin(is_active=True)), {active.pk})


class SearchTests(SelectorTestCase):
    def test_words_match_in_any_order(self):
        product = make_product(name="گوشی هوشمند سامسونگ A15")
        make_product(name="لپ‌تاپ ایسوس")
        self.assertEqual(
            ids(list_products_for_admin(search="سامسونگ گوشی")), {product.pk}
        )

    def test_all_words_are_required(self):
        make_product(name="گوشی سامسونگ A15")
        self.assertEqual(ids(list_products_for_admin(search="گوشی شیائومی")), set())

    def test_arabic_kaf_finds_persian_name(self):
        product = make_product(name="\u06a9\u062a\u0627\u0628 \u062c\u0627\u0645\u0639")
        make_product(name="مداد")
        result = list_products_for_admin(search="\u0643\u062a\u0627\u0628")
        self.assertEqual(ids(result), {product.pk})

    def test_digits_only_search_matches_exact_barcode(self):
        product = make_product(name="شیر")
        make_barcode(product, code="6260000000001")
        make_product(name="ماست")
        self.assertEqual(
            ids(list_products_for_admin(search="6260000000001")), {product.pk}
        )
        self.assertEqual(ids(list_products_for_admin(search="626000000000")), set())

    def test_barcode_of_invisible_product_gives_nothing_to_store(self):
        product = make_product(store=self.store_b, status=DRAFT)
        make_barcode(product, code="6260000000002")
        self.assertEqual(
            ids(list_products_for_store(self.store_a, search="6260000000002")), set()
        )

    def test_blank_search_applies_no_filter(self):
        first = make_product()
        second = make_product()
        self.assertEqual(
            ids(list_products_for_admin(search="   ")), {first.pk, second.pk}
        )


class BarcodeLookupTests(SelectorTestCase):
    def test_find_product_by_barcode_returns_owner(self):
        product = make_product(store=self.store_b, status=DRAFT)
        make_barcode(product, code="6260000000003")
        self.assertEqual(find_product_by_barcode("6260000000003").pk, product.pk)

    def test_find_product_by_barcode_unknown_is_none(self):
        self.assertIsNone(find_product_by_barcode("6260000000999"))

    def test_visible_lookup_returns_own_draft(self):
        product = make_product(store=self.store_a, status=DRAFT)
        make_barcode(product, code="6260000000004")
        found = find_visible_by_barcode(self.store_a, "6260000000004")
        self.assertEqual(found.pk, product.pk)

    def test_visible_lookup_hides_other_store_draft(self):
        product = make_product(store=self.store_b, status=DRAFT)
        make_barcode(product, code="6260000000005")
        self.assertIsNone(find_visible_by_barcode(self.store_a, "6260000000005"))

    def test_visible_lookup_returns_other_store_approved(self):
        product = make_product(store=self.store_b, status=APPROVED)
        make_barcode(product, code="6260000000006")
        found = find_visible_by_barcode(self.store_a, "6260000000006")
        self.assertEqual(found.pk, product.pk)