from apps.catalog.factories import (
    make_attribute,
    make_category,
    make_option,
    make_variant,
)
from apps.catalog.marketplace import selectors
from apps.catalog.models import CategoryAttribute
from apps.catalog.tests.marketplace.base import MISSING_ID, MarketplaceTestBase

Role = CategoryAttribute.Role


class AttributeOptionsTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.category = make_category()
        self.attr = make_attribute()
        self.red = make_option(self.attr, label="Red")

    def link(self, attribute, category, *, role=Role.SPEC, **values):
        values.setdefault("is_filterable", True)
        return CategoryAttribute.objects.create(
            category=category, attribute=attribute, role=role, **values
        )

    def result(self, category):
        return selectors.list_marketplace_attribute_options(category_id=category.pk)

    def counts(self, category):
        return {
            row["id"]: {opt["id"]: opt["product_count"] for opt in row["options"]}
            for row in self.result(category)
        }

    def test_no_category_returns_empty(self):
        self.assertEqual(selectors.list_marketplace_attribute_options(), [])

    def test_unknown_category_returns_empty(self):
        self.assertEqual(
            selectors.list_marketplace_attribute_options(category_id=MISSING_ID), []
        )

    def test_spec_option_counts_products(self):
        self.link(self.attr, self.category)
        for _ in range(2):
            product, _variant = self.listed_product(self.category)
            self.add_spec(product, self.red)
        self.assertEqual(
            self.counts(self.category), {self.attr.pk: {self.red.pk: 2}}
        )

    def test_variant_option_of_hidden_variant_is_not_counted(self):
        self.link(self.attr, self.category, role=Role.VARIANT)
        product, _variant = self.listed_product(self.category)
        hidden = make_variant(product, name="Hidden", is_default=False)
        self.add_variant_option(hidden, self.red)
        self.assertEqual(self.counts(self.category), {})

    def test_two_variants_of_one_product_count_once(self):
        self.link(self.attr, self.category, role=Role.VARIANT)
        product, first = self.listed_product(self.category)
        second = make_variant(product, name="B", is_default=False)
        self.offer(second)
        self.add_variant_option(first, self.red)
        self.add_variant_option(second, self.red)
        self.assertEqual(
            self.counts(self.category), {self.attr.pk: {self.red.pk: 1}}
        )

    def test_not_filterable_link_is_hidden(self):
        self.link(self.attr, self.category, is_filterable=False)
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        self.assertEqual(self.counts(self.category), {})

    def test_inactive_option_is_hidden(self):
        hidden = make_option(self.attr, label="Gone", is_active=False)
        self.link(self.attr, self.category)
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, hidden)
        self.assertEqual(self.counts(self.category), {})

    def test_option_without_products_is_hidden(self):
        self.link(self.attr, self.category)
        self.listed_product(self.category)
        self.assertEqual(self.counts(self.category), {})

    def test_link_of_parent_applies_to_child(self):
        parent = make_category()
        child = make_category(parent=parent)
        self.link(self.attr, parent)
        product, _variant = self.listed_product(child)
        self.add_spec(product, self.red)
        self.assertEqual(self.counts(child), {self.attr.pk: {self.red.pk: 1}})

    def test_link_of_child_overrides_parent(self):
        parent = make_category()
        child = make_category(parent=parent)
        self.link(self.attr, parent)
        self.link(self.attr, child, is_filterable=False)
        product, _variant = self.listed_product(child)
        self.add_spec(product, self.red)
        self.assertEqual(self.counts(child), {})
        self.assertEqual(self.counts(parent), {self.attr.pk: {self.red.pk: 1}})

    def test_counts_products_of_subcategories(self):
        parent = make_category()
        child = make_category(parent=parent)
        self.link(self.attr, parent)
        product, _variant = self.listed_product(child)
        self.add_spec(product, self.red)
        self.assertEqual(self.counts(parent), {self.attr.pk: {self.red.pk: 1}})

    def test_product_without_visible_offer_is_not_counted(self):
        self.link(self.attr, self.category)
        product, _variant = self.listed_product(self.category, offer=False)
        self.add_spec(product, self.red)
        self.assertEqual(self.counts(self.category), {})

    def test_spec_link_ignores_variant_values(self):
        self.link(self.attr, self.category, role=Role.SPEC)
        _product, variant = self.listed_product(self.category)
        self.add_variant_option(variant, self.red)
        self.assertEqual(self.counts(self.category), {})

    def test_variant_link_ignores_spec_values(self):
        self.link(self.attr, self.category, role=Role.VARIANT)
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        self.assertEqual(self.counts(self.category), {})

    def test_products_of_other_category_are_not_counted(self):
        self.link(self.attr, self.category)
        product, _variant = self.listed_product(make_category())
        self.add_spec(product, self.red)
        self.assertEqual(self.counts(self.category), {})

    def test_row_fields(self):
        colored = make_option(self.attr, label="Blue", color_code="#0000ff")
        self.link(self.attr, self.category)
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, colored)
        result = self.result(self.category)
        self.assertEqual(len(result), 1)
        row = result[0]
        self.assertEqual(set(row), {"id", "name", "value_type", "options"})
        self.assertEqual(row["id"], self.attr.pk)
        self.assertEqual(row["name"], self.attr.name)
        self.assertEqual(row["value_type"], "select")
        self.assertEqual(
            row["options"],
            [
                {
                    "id": colored.pk,
                    "name": "Blue",
                    "color_code": "#0000ff",
                    "product_count": 1,
                }
            ],
        )

    def test_attributes_follow_link_sort_order(self):
        other = make_attribute()
        blue = make_option(other, label="Blue")
        self.link(self.attr, self.category, sort_order=2)
        self.link(other, self.category, sort_order=1)
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        self.add_spec(product, blue)
        ids = [row["id"] for row in self.result(self.category)]
        self.assertEqual(ids, [other.pk, self.attr.pk])