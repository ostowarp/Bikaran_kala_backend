from apps.catalog.factories import make_attribute, make_category, make_option, make_variant
from apps.catalog.marketplace import selectors
from apps.catalog.tests.marketplace.base import MISSING_ID, MarketplaceTestBase


class OptionFilterTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.category = make_category()
        self.colour = make_attribute()
        self.red = make_option(self.colour, label="Red")
        self.blue = make_option(self.colour, label="Blue")
        self.size = make_attribute()
        self.big = make_option(self.size, label="Big")

    def run_filter(self, *option_ids):
        queryset = selectors.list_marketplace_products()
        return self.ids(selectors.filter_by_options(queryset, option_ids))

    def test_no_options_returns_everything(self):
        product, _variant = self.listed_product(self.category)
        queryset = selectors.list_marketplace_products()
        self.assertEqual(self.ids(selectors.filter_by_options(queryset, None)), {product.pk})
        self.assertEqual(self.ids(selectors.filter_by_options(queryset, [])), {product.pk})

    def test_matches_spec_option(self):
        first, _ = self.listed_product(self.category)
        self.listed_product(self.category)
        self.add_spec(first, self.red)
        self.assertEqual(self.run_filter(self.red.pk), {first.pk})

    def test_matches_variant_option(self):
        first, variant = self.listed_product(self.category)
        self.listed_product(self.category)
        self.add_variant_option(variant, self.red)
        self.assertEqual(self.run_filter(self.red.pk), {first.pk})

    def test_variant_option_of_hidden_variant_is_ignored(self):
        product, _variant = self.listed_product(self.category)
        hidden = make_variant(product, name="Hidden", is_default=False)
        self.add_variant_option(hidden, self.red)
        self.assertEqual(self.run_filter(self.red.pk), set())

    def test_options_of_same_attribute_are_or(self):
        first, _ = self.listed_product(self.category)
        second, _ = self.listed_product(self.category)
        self.listed_product(self.category)
        self.add_spec(first, self.red)
        self.add_spec(second, self.blue)
        self.assertEqual(
            self.run_filter(self.red.pk, self.blue.pk), {first.pk, second.pk}
        )

    def test_options_of_different_attributes_are_and(self):
        both, _ = self.listed_product(self.category)
        only_red, _ = self.listed_product(self.category)
        self.add_spec(both, self.red)
        self.add_spec(both, self.big)
        self.add_spec(only_red, self.red)
        self.assertEqual(self.run_filter(self.red.pk, self.big.pk), {both.pk})

    def test_unknown_option_gives_empty_list(self):
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        self.assertEqual(self.run_filter(self.red.pk, MISSING_ID), set())

    def test_duplicate_ids_are_fine(self):
        product, _variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        self.assertEqual(self.run_filter(self.red.pk, self.red.pk), {product.pk})

    def test_product_matching_by_spec_and_variant_appears_once(self):
        product, variant = self.listed_product(self.category)
        self.add_spec(product, self.red)
        self.add_variant_option(variant, self.red)
        queryset = selectors.filter_by_options(
            selectors.list_marketplace_products(), [self.red.pk]
        )
        self.assertEqual(len(list(queryset)), 1)