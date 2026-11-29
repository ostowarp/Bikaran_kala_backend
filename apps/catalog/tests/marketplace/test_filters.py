from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import Brand, Category

from .base import MarketplaceTestBase, Status


class MarketplaceFilterTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.url = reverse("marketplace-product-list")
        self.root = Category.objects.create(name="Root", slug="root")
        self.child = Category.objects.create(
            name="Child", slug="child", parent=self.root
        )
        self.leaf = Category.objects.create(name="Leaf", slug="leaf", parent=self.child)
        self.other_category = Category.objects.create(name="Other", slug="other")
        self.brand_a = Brand.objects.create(name="Brand A", slug="brand-a")
        self.brand_b = Brand.objects.create(name="Brand B", slug="brand-b")

    def product_in(self, name, *, category=None, brand=None, online=True):
        product = make_product(
            store=self.store,
            created_by=self.owner,
            status=Status.APPROVED,
            name=name,
            category=category,
            brand=brand,
        )
        self.offer(
            variant=make_variant(product, is_default=True), online_enabled=online
        )
        return product

    def found(self, **params):
        response = self.api.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return {row["id"] for row in response.data["results"]}

    def test_category_filter_includes_descendants(self):
        in_root = self.product_in("A", category=self.root)
        in_child = self.product_in("B", category=self.child)
        in_leaf = self.product_in("C", category=self.leaf)
        self.product_in("D", category=self.other_category)
        self.assertEqual(
            self.found(category_id=self.root.pk),
            {in_root.pk, in_child.pk, in_leaf.pk},
        )

    def test_leaf_category_excludes_parent_products(self):
        self.product_in("A", category=self.root)
        in_leaf = self.product_in("B", category=self.leaf)
        self.assertEqual(self.found(category_id=self.leaf.pk), {in_leaf.pk})

    def test_category_filter_reaches_fifth_level(self):
        level4 = Category.objects.create(
            name="Level4", slug="level4", parent=self.leaf
        )
        level5 = Category.objects.create(
            name="Level5", slug="level5", parent=level4
        )
        in_level5 = self.product_in("E", category=level5)
        in_leaf = self.product_in("F", category=self.leaf)
        both = {in_level5.pk, in_leaf.pk}
        self.assertEqual(self.found(category_id=self.root.pk), both)
        self.assertEqual(self.found(category_id=self.leaf.pk), both)
        self.assertEqual(self.found(category_id=level4.pk), {in_level5.pk})
        self.assertEqual(self.found(category_id=level5.pk), {in_level5.pk})

    def test_unknown_category_gives_empty_list(self):
        self.product_in("A", category=self.root)
        self.assertEqual(self.found(category_id=999999), set())

    def test_brand_filter(self):
        wanted = self.product_in("A", brand=self.brand_a)
        self.product_in("B", brand=self.brand_b)
        self.product_in("C")
        self.assertEqual(self.found(brand_id=self.brand_a.pk), {wanted.pk})

    def test_search_requires_all_terms_and_ignores_case(self):
        case = self.product_in("Red Phone Case")
        shoe = self.product_in("Red Shoe")
        self.assertEqual(self.found(search="red case"), {case.pk})
        self.assertEqual(self.found(search="RED"), {case.pk, shoe.pk})
        self.assertEqual(self.found(search="red blue"), set())

    def test_search_treats_arabic_letters_like_persian(self):
        bag = self.product_in("\u06a9\u06cc\u0641 \u0686\u0631\u0645")
        self.product_in("Other")
        self.assertEqual(self.found(search="\u0643\u064a\u0641"), {bag.pk})

    def test_filters_combine_with_and(self):
        wanted = self.product_in("Red Bag", category=self.leaf, brand=self.brand_a)
        self.product_in("Red Bag", category=self.leaf, brand=self.brand_b)
        self.product_in("Blue Bag", category=self.leaf, brand=self.brand_a)
        self.product_in("Red Bag", category=self.other_category, brand=self.brand_a)
        self.assertEqual(
            self.found(
                category_id=self.root.pk, brand_id=self.brand_a.pk, search="red"
            ),
            {wanted.pk},
        )

    def test_filters_never_reveal_hidden_products(self):
        self.product_in("Hidden", category=self.leaf, brand=self.brand_a, online=False)
        self.assertEqual(self.found(category_id=self.leaf.pk), set())
        self.assertEqual(self.found(brand_id=self.brand_a.pk), set())
        self.assertEqual(self.found(search="hidden"), set())

    def test_non_numeric_ids_are_400(self):
        for name in ("category_id", "brand_id"):
            with self.subTest(name=name):
                response = self.api.get(self.url, {name: "abc"})
                self.assertEqual(response.status_code, 400)

    def test_too_long_search_is_400(self):
        response = self.api.get(self.url, {"search": "a" * 101})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.api.get(self.url, {"search": "a" * 100}).status_code, 200)

    def test_blank_filters_are_ignored(self):
        first = self.product_in("A", category=self.leaf)
        second = self.product_in("B")
        self.assertEqual(
            self.found(category_id="", brand_id="", search="   "),
            {first.pk, second.pk},
        )