from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import make_attribute, make_category, make_option
from apps.catalog.models import CategoryAttribute
from apps.catalog.tests.marketplace.base import MISSING_ID, MarketplaceTestBase


class AttributeApiBase(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.api = APIClient()
        self.category = make_category()
        self.attr = make_attribute()
        self.red = make_option(self.attr, label="Red")
        self.blue = make_option(self.attr, label="Blue")
        CategoryAttribute.objects.create(
            category=self.category, attribute=self.attr, is_filterable=True
        )


class AttributeFiltersEndpointTests(AttributeApiBase):
    def setUp(self):
        super().setUp()
        self.url = reverse("marketplace-filters")

    def test_attributes_empty_without_category(self):
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        response = self.api.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["attributes"], [])

    def test_attributes_for_category(self):
        first, _variant = self.listed_product(self.category)
        second, _variant = self.listed_product(self.category)
        self.add_spec(first, self.red)
        self.add_spec(first, self.blue)
        self.add_spec(second, self.red)
        response = self.api.get(self.url, {"category_id": self.category.pk})
        self.assertEqual(response.status_code, 200)
        rows = response.data["attributes"]
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(set(row), {"id", "name", "value_type", "options"})
        self.assertEqual(row["id"], self.attr.pk)
        self.assertEqual(
            set(row["options"][0]), {"id", "name", "color_code", "product_count"}
        )
        counts = {option["id"]: option["product_count"] for option in row["options"]}
        self.assertEqual(counts, {self.red.pk: 2, self.blue.pk: 1})

    def test_unknown_category_gives_empty_attributes(self):
        response = self.api.get(self.url, {"category_id": MISSING_ID})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["attributes"], [])
        self.assertEqual(response.data["brands"], [])


class OptionsParameterTests(AttributeApiBase):
    def setUp(self):
        super().setUp()
        self.url = reverse("marketplace-product-list")

    def found(self, **params):
        response = self.api.get(self.url, params)
        self.assertEqual(response.status_code, 200)
        return {row["id"] for row in response.data["results"]}

    def test_options_filter_narrows_list(self):
        red_product, _variant = self.listed_product(self.category)
        self.listed_product(self.category)
        self.add_spec(red_product, self.red)
        self.assertEqual(self.found(options=str(self.red.pk)), {red_product.pk})

    def test_options_of_same_attribute_are_or(self):
        first, _variant = self.listed_product(self.category)
        second, _variant = self.listed_product(self.category)
        self.listed_product(self.category)
        self.add_spec(first, self.red)
        self.add_spec(second, self.blue)
        value = f"{self.red.pk},{self.blue.pk}"
        self.assertEqual(self.found(options=value), {first.pk, second.pk})

    def test_options_combine_with_category_filter(self):
        inside, _variant = self.listed_product(self.category)
        outside, _variant = self.listed_product(make_category())
        self.add_spec(inside, self.red)
        self.add_spec(outside, self.red)
        self.assertEqual(
            self.found(options=str(self.red.pk), category_id=self.category.pk),
            {inside.pk},
        )

    def test_blank_options_is_ignored(self):
        product, _variant = self.listed_product(self.category)
        self.assertEqual(self.found(options=""), {product.pk})

    def test_spaces_and_trailing_comma_are_accepted(self):
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        value = f"{self.red.pk}, {self.blue.pk},"
        self.assertEqual(self.found(options=value), {product.pk})

    def test_unknown_option_gives_empty_list(self):
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        self.assertEqual(self.found(options=str(MISSING_ID)), set())

    def test_huge_option_id_gives_empty_list(self):
        self.listed_product(self.category)
        self.assertEqual(self.found(options=str(10**20)), set())

    def test_bad_options_give_400(self):
        for value in ("abc", "1.5", "-1", f"{self.red.pk},x", "1;2", "\u06f3"):
            with self.subTest(value=value):
                response = self.api.get(self.url, {"options": value})
                self.assertEqual(response.status_code, 400)

    def test_limit_of_fifty_options(self):
        too_many = ",".join(str(MISSING_ID + n) for n in range(51))
        response = self.api.get(self.url, {"options": too_many})
        self.assertEqual(response.status_code, 400)
        allowed = ",".join(str(MISSING_ID + n) for n in range(50))
        self.assertEqual(self.found(options=allowed), set())