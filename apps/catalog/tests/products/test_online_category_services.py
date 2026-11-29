from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.factories import make_category, make_product, make_variant
from apps.catalog.products.services import update_product
from apps.catalog.tests.store_products.base import StoreProductTestBase


class OnlineProductCategoryServiceTests(StoreProductTestBase):
    def setUp(self):
        super().setUp()
        self.category = make_category()
        self.product.category = self.category
        self.product.save(update_fields=["category"])

    def _change_category(self, category):
        update_product(
            actor=self.owner,
            store=None,
            product=self.product,
            category=category,
        )

    def _mark_online(self, offer):
        offer.online_enabled = True
        offer.save(update_fields=["online_enabled"])

    def test_cannot_clear_category_when_one_offer_is_online(self):
        self.offer(self.red)
        self._mark_online(self.offer(self.blue, store=self.other_store))

        with self.assertRaisesMessage(CatalogValidationError, "فروش آنلاین"):
            self._change_category(None)

        self.product.refresh_from_db()
        self.assertEqual(self.product.category_id, self.category.pk)

    def test_can_clear_category_when_only_another_product_is_online(self):
        self.offer(self.red)
        other = make_product(
            created_by=self.owner,
            category=self.category,
            status=self.product.status,
        )
        self._mark_online(self.offer(make_variant(other, is_default=True)))

        self._change_category(None)

        self.product.refresh_from_db()
        self.assertIsNone(self.product.category_id)

    def test_can_switch_category_when_an_offer_is_online(self):
        self._mark_online(self.offer(self.red))
        target = make_category()

        self._change_category(target)

        self.product.refresh_from_db()
        self.assertEqual(self.product.category_id, target.pk)