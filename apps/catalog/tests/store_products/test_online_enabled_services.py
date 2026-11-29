from django.db import connection
from django.test.utils import CaptureQueriesContext

from apps.catalog.exceptions import CatalogValidationError
from apps.catalog.factories import make_category
from apps.catalog.models import CatalogProduct, PriceKind
from apps.catalog.store_products import price_services, services
from apps.core.models import AuditLog
from apps.pricing.factories import make_currency
from apps.stores.models import Store, StoreStatus

from .base import Status, StoreProductTestBase


class OnlineEnabledServiceTests(StoreProductTestBase):
    def setUp(self):
        super().setUp()
        self.store.status = StoreStatus.ACTIVE
        self.store.save(update_fields=["status"])
        self.item = self.offer(self.red)
        self.currency = make_currency()
        self.category = make_category()
        self.product.category = self.category
        self.product.save(update_fields=["category"])

    def _set_price(self, kind=PriceKind.SALE):
        return price_services.set_price(
            actor=self.owner,
            store=self.store,
            store_product=self.item,
            kind=kind,
            amount="100",
            currency=self.currency,
        )

    def _update(self, **changes):
        return services.update_store_product(
            actor=self.owner, store=self.store, store_product=self.item, **changes
        )

    def _assert_cannot_enable(self, **changes):
        with self.assertRaises(CatalogValidationError):
            self._update(online_enabled=True, **changes)
        self.item.refresh_from_db()
        self.assertFalse(self.item.online_enabled)

    def _mark_already_online(self, *, is_active=True):
        self.item.online_enabled = True
        self.item.is_active = is_active
        self.item.save(update_fields=["online_enabled", "is_active"])

    def test_enables_and_records_change(self):
        self._set_price()
        with self.captureOnCommitCallbacks(execute=True):
            updated = self._update(online_enabled=True)
        self.assertTrue(updated.online_enabled)
        self.item.refresh_from_db()
        self.assertTrue(self.item.online_enabled)
        log = AuditLog.objects.get(action="catalog.store_product_updated")
        self.assertEqual(log.metadata["changed"]["online_enabled"], [False, True])

    def test_rejects_unapproved_catalog_product(self):
        self._set_price()
        self.product.status = Status.DRAFT
        self.product.save(update_fields=["status"])
        self._assert_cannot_enable()

    def test_rejects_inactive_catalog_product(self):
        self._set_price()
        self.product.is_active = False
        self.product.save(update_fields=["is_active"])
        self._assert_cannot_enable()

    def test_rejects_inactive_store_product(self):
        self._set_price()
        self.item.is_active = False
        self.item.save(update_fields=["is_active"])
        self._assert_cannot_enable()

    def test_rejects_missing_price(self):
        self._assert_cannot_enable()

    def test_other_price_kinds_do_not_count(self):
        self._set_price(PriceKind.PURCHASE)
        self._set_price(PriceKind.WHOLESALE)
        self._assert_cannot_enable()

    def test_checks_current_store_status_from_database(self):
        self._set_price()
        for status in (StoreStatus.PENDING, StoreStatus.SUSPENDED):
            with self.subTest(status=status):
                Store.objects.filter(pk=self.store.pk).update(status=status)
                self.assertEqual(self.store.status, StoreStatus.ACTIVE)
                self._assert_cannot_enable()

    def test_can_reactivate_and_enable_together(self):
        self._set_price()
        self.item.is_active = False
        self.item.save(update_fields=["is_active"])
        self._update(is_active=True, online_enabled=True)
        self.item.refresh_from_db()
        self.assertTrue(self.item.is_active)
        self.assertTrue(self.item.online_enabled)

    def test_rejects_deactivate_and_enable_together(self):
        self._set_price()
        self._assert_cannot_enable(is_active=False)
        self.assertTrue(self.item.is_active)

    def test_disables_without_requirements_and_records_change(self):
        self._mark_already_online(is_active=False)
        self.product.is_active = False
        self.product.save(update_fields=["is_active"])
        self.store.status = StoreStatus.SUSPENDED
        self.store.save(update_fields=["status"])
        with self.captureOnCommitCallbacks(execute=True):
            self._update(online_enabled=False)
        self.item.refresh_from_db()
        self.assertFalse(self.item.online_enabled)
        log = AuditLog.objects.get(action="catalog.store_product_updated")
        self.assertEqual(log.metadata["changed"]["online_enabled"], [True, False])

    def test_updating_sku_does_not_recheck_already_enabled_offer(self):
        self._mark_already_online()
        self._update(sku="SKU-ONLINE")
        self.item.refresh_from_db()
        self.assertEqual(self.item.sku, "SKU-ONLINE")
        self.assertTrue(self.item.online_enabled)

    def test_repeating_true_is_noop_even_without_price(self):
        self._mark_already_online()
        with self.captureOnCommitCallbacks(execute=True):
            updated = self._update(online_enabled=True)
        self.assertTrue(updated.online_enabled)
        self.assertFalse(
            AuditLog.objects.filter(action="catalog.store_product_updated").exists()
        )

    def test_rejects_values_that_are_not_bool(self):
        self._set_price()
        for value in (None, 0, 1, "true", "false"):
            with self.subTest(value=value):
                with self.assertRaises(CatalogValidationError):
                    self._update(online_enabled=value)
        self.item.refresh_from_db()
        self.assertFalse(self.item.online_enabled)

    def test_rejects_product_without_category(self):
        self._set_price()
        self.product.category = None
        self.product.save(update_fields=["category"])
        self._assert_cannot_enable()

    def test_disabling_does_not_need_category(self):
        self._mark_already_online()
        self.product.category = None
        self.product.save(update_fields=["category"])
        with self.captureOnCommitCallbacks(execute=True):
            self._update(online_enabled=False)
        self.item.refresh_from_db()
        self.assertFalse(self.item.online_enabled)

    def test_editing_sku_of_online_offer_without_category_is_allowed(self):
        self._mark_already_online()
        self.product.category = None
        self.product.save(update_fields=["category"])
        self._update(sku="SKU-LEGACY")
        self.item.refresh_from_db()
        self.assertEqual(self.item.sku, "SKU-LEGACY")
        self.assertTrue(self.item.online_enabled)

    def test_enabling_locks_catalog_product(self):
        self._set_price()
        with CaptureQueriesContext(connection) as queries:
            with self.captureOnCommitCallbacks(execute=True):
                self._update(online_enabled=True)

        table = CatalogProduct._meta.db_table
        locked_product_queries = [
            query["sql"]
            for query in queries.captured_queries
            if f'FROM "{table}"' in query["sql"]
            and "FOR UPDATE" in query["sql"]
        ]
        self.assertEqual(len(locked_product_queries), 1)
        self.item.refresh_from_db()
        self.assertTrue(self.item.online_enabled)

    def test_online_check_uses_fresh_product_category(self):
        self._set_price()
        cached_product = self.item.variant.product
        CatalogProduct.objects.filter(pk=self.product.pk).update(category=None)
        self.assertEqual(cached_product.category_id, self.category.pk)
        with self.assertRaisesMessage(
            CatalogValidationError, "کالا باید دسته داشته باشد"
        ):
            services._check_can_enable_online(self.item, is_active=True)