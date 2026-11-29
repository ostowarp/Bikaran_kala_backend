from apps.catalog.exceptions import CatalogItemNotFoundError
from apps.catalog.factories import (
    make_brand,
    make_category,
    make_product,
    make_variant,
)
from apps.catalog.marketplace import selectors
from apps.catalog.models import Brand, CatalogProduct, Category
from apps.catalog.tests.marketplace.base import MarketplaceTestBase, Status


class InactiveCategoryAndBrandTests(MarketplaceTestBase):
    """دسته یا برند غیرفعال کالا را از بازارگاه پنهان می‌کند (خود کالا دست‌نخورده می‌ماند)."""

    def setUp(self):
        super().setUp()
        self.offer()

    def visible(self):
        return self.ids(selectors.list_marketplace_products())

    def place(self, product, **values):
        CatalogProduct.objects.filter(pk=product.pk).update(**values)

    def deactivate(self, category):
        Category.objects.filter(pk=category.pk).update(is_active=False)

    def test_active_category_and_brand_are_visible(self):
        self.place(self.product, category=make_category(), brand=make_brand())
        self.assertIn(self.product.pk, self.visible())

    def test_inactive_category_hides_product(self):
        category = make_category()
        self.place(self.product, category=category)
        self.deactivate(category)
        self.assertNotIn(self.product.pk, self.visible())

    def test_inactive_parent_category_hides_product(self):
        parent = make_category()
        child = make_category(parent=parent)
        self.place(self.product, category=child)
        self.deactivate(parent)
        self.assertNotIn(self.product.pk, self.visible())

    def test_inactive_grandparent_category_hides_product(self):
        root = make_category()
        middle = make_category(parent=root)
        leaf = make_category(parent=middle)
        self.place(self.product, category=leaf)
        self.deactivate(root)
        self.assertNotIn(self.product.pk, self.visible())

    def five_levels(self):
        levels = [make_category()]
        for _ in range(4):
            levels.append(make_category(parent=levels[-1]))
        return levels

    def test_inactive_root_of_five_level_category_hides_product(self):
        levels = self.five_levels()
        self.place(self.product, category=levels[4])
        self.deactivate(levels[0])
        self.assertNotIn(self.product.pk, self.visible())

    def test_inactive_fourth_level_category_hides_product(self):
        levels = self.five_levels()
        self.place(self.product, category=levels[4])
        self.deactivate(levels[3])
        self.assertNotIn(self.product.pk, self.visible())

    def test_active_five_level_category_is_visible(self):
        levels = self.five_levels()
        self.place(self.product, category=levels[4])
        self.assertIn(self.product.pk, self.visible())

    def test_inactive_category_keeps_other_categories_visible(self):
        hidden_category = make_category()
        other_category = make_category()
        other = make_product(
            store=self.store,
            created_by=self.owner,
            name="Other",
            status=Status.APPROVED,
            category=other_category,
        )
        other_variant = make_variant(other, name="Blue", is_default=True)
        self.offer(other_variant)
        self.place(self.product, category=hidden_category)
        self.deactivate(hidden_category)
        visible = self.visible()
        self.assertNotIn(self.product.pk, visible)
        self.assertIn(other.pk, visible)

    def test_inactive_brand_hides_product(self):
        brand = make_brand(is_active=False)
        self.place(self.product, brand=brand)
        self.assertNotIn(self.product.pk, self.visible())

    def test_product_without_brand_is_visible(self):
        self.place(self.product, category=make_category())
        self.product.refresh_from_db()
        self.assertIsNone(self.product.brand_id)
        self.assertIn(self.product.pk, self.visible())

    def test_product_without_category_is_visible(self):
        self.place(self.product, brand=make_brand())
        self.product.refresh_from_db()
        self.assertIsNone(self.product.category_id)
        self.assertIn(self.product.pk, self.visible())

    def test_reactivating_brings_product_back(self):
        category = make_category()
        brand = make_brand()
        self.place(self.product, category=category, brand=brand)
        self.deactivate(category)
        Brand.objects.filter(pk=brand.pk).update(is_active=False)
        self.assertNotIn(self.product.pk, self.visible())
        Category.objects.filter(pk=category.pk).update(is_active=True)
        self.assertNotIn(self.product.pk, self.visible())
        Brand.objects.filter(pk=brand.pk).update(is_active=True)
        self.assertIn(self.product.pk, self.visible())

    def test_hidden_product_detail_is_not_found(self):
        category = make_category()
        self.place(self.product, category=category)
        self.deactivate(category)
        with self.assertRaises(CatalogItemNotFoundError):
            selectors.get_marketplace_detail(self.product.pk)