from apps.catalog.factories import (
    make_brand,
    make_category,
    make_product,
    make_variant,
)
from apps.catalog.marketplace import selectors
from apps.catalog.models import Category
from apps.catalog.tests.marketplace.base import (
    MISSING_ID,
    MarketplaceTestBase,
    Status,
    make_active_store,
)


class BrandOptionsTests(MarketplaceTestBase):
    def setUp(self):
        super().setUp()
        self.offer()

    def make_listed(self, *, brand=None, category=None, offer=True):
        """کالای APPROVED با یک واریانت؛ واریانت را برمی‌گرداند."""
        product = make_product(
            store=self.store,
            created_by=self.owner,
            status=Status.APPROVED,
            brand=brand,
            category=category,
        )
        variant = make_variant(product, name="V", is_default=True)
        if offer:
            self.offer(variant)
        return variant

    def counts(self, **kwargs):
        rows = selectors.list_marketplace_brand_options(**kwargs)
        return {row.pk: row.product_count for row in rows}

    def test_counts_visible_products_per_brand(self):
        first, second = make_brand(), make_brand()
        self.make_listed(brand=first)
        self.make_listed(brand=first)
        self.make_listed(brand=second)
        self.assertEqual(self.counts(), {first.pk: 2, second.pk: 1})

    def test_same_product_in_two_stores_counts_once(self):
        brand = make_brand()
        variant = self.make_listed(brand=brand)
        _, other_store = make_active_store()
        self.offer(variant, other_store)
        self.assertEqual(self.counts(), {brand.pk: 1})

    def test_product_without_visible_offer_is_not_counted(self):
        self.make_listed(brand=make_brand(), offer=False)
        self.assertEqual(self.counts(), {})

    def test_inactive_brand_is_not_listed(self):
        self.make_listed(brand=make_brand(is_active=False))
        self.assertEqual(self.counts(), {})

    def test_products_without_brand_are_ignored(self):
        self.make_listed()
        self.assertEqual(self.counts(), {})

    def test_category_filter_includes_descendants(self):
        parent = make_category()
        child = make_category(parent=parent)
        inside, outside = make_brand(), make_brand()
        self.make_listed(brand=inside, category=child)
        self.make_listed(brand=outside, category=make_category())
        ids = selectors.category_with_descendant_ids(parent.pk)
        self.assertEqual(self.counts(category_ids=ids), {inside.pk: 1})

    def test_unknown_category_gives_nothing(self):
        self.make_listed(brand=make_brand())
        self.assertEqual(self.counts(category_ids=[MISSING_ID]), {})

    def test_products_of_inactive_category_are_not_counted(self):
        category = make_category()
        self.make_listed(brand=make_brand(), category=category)
        Category.objects.filter(pk=category.pk).update(is_active=False)
        self.assertEqual(self.counts(), {})

    def test_brands_are_sorted_by_name(self):
        beta = make_brand(name="Beta")
        alpha = make_brand(name="Alpha")
        self.make_listed(brand=beta)
        self.make_listed(brand=alpha)
        rows = selectors.list_marketplace_brand_options()
        self.assertEqual([row.pk for row in rows], [alpha.pk, beta.pk]) 