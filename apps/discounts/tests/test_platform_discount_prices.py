"""Tests of the platform discount in the marketplace price."""
from datetime import timedelta

from django.db.models import OuterRef
from django.utils import timezone

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import CatalogProduct, Category, StoreProduct
from apps.discounts.models import PlatformDiscount
from apps.discounts.price_queries import best_ends_at, best_percent
from apps.discounts.tests.base import DiscountTestBase

Target = PlatformDiscount.Target


def read(offer):
    """(percent, ends_at) of the best discount on one offer."""
    row = (
        StoreProduct.objects.filter(pk=offer.pk)
        .annotate(
            best=best_percent(OuterRef("store_id"), OuterRef("pk")),
            best_end=best_ends_at(OuterRef("store_id"), OuterRef("pk")),
        )
        .get()
    )
    return row.best, row.best_end


class PlatformPriceBase(DiscountTestBase):
    def platform(self, percent=10, target=Target.ALL, **values):
        values.setdefault("created_by", self.owner)
        return PlatformDiscount.objects.create(
            target_type=target, percent=percent, **values
        )

    def category(self, name, parent=None):
        return Category.objects.create(name=name, slug=name, parent=parent)

    def put_in(self, category):
        self.product.category = category
        self.product.save()

    def offer_of(self, store, owner, name):
        product = make_product(
            store=store,
            created_by=owner,
            name=name,
            status=CatalogProduct.Status.APPROVED,
        )
        variant = make_variant(product, name="Base", is_default=True)
        return StoreProduct.objects.create(
            store=store, variant=variant, created_by=owner
        )


class PercentTests(PlatformPriceBase):
    def test_nothing_gives_none(self):
        self.assertEqual(read(self.offer), (None, None))

    def test_all_target_applies(self):
        self.platform(15)
        self.assertEqual(read(self.offer), (15, None))

    def test_seller_alone_is_unchanged(self):
        self.discount(percent=10)
        self.assertEqual(read(self.offer), (10, None))

    def test_platform_wins_when_higher(self):
        self.discount(percent=10)
        self.platform(15)
        self.assertEqual(read(self.offer)[0], 15)

    def test_seller_wins_when_higher(self):
        self.discount(percent=20)
        self.platform(5)
        self.assertEqual(read(self.offer)[0], 20)

    def test_equal_percents_do_not_add(self):
        self.discount(percent=10)
        self.platform(10)
        self.assertEqual(read(self.offer)[0], 10)

    def test_best_of_several_platform_discounts(self):
        self.platform(10)
        self.platform(25)
        self.platform(15)
        self.assertEqual(read(self.offer)[0], 25)

    def test_applies_to_every_store(self):
        owner, store = make_store()
        other = self.offer_of(store, owner, "Second")
        self.platform(12)
        self.assertEqual(read(other)[0], 12)

    def test_not_current_discounts_are_ignored(self):
        now = timezone.now()
        self.platform(10, is_active=False)
        self.platform(11, ends_at=now - timedelta(hours=1))
        self.platform(12, starts_at=now + timedelta(hours=1))
        self.assertEqual(read(self.offer), (None, None))

    def test_seller_discount_survives_a_dead_platform_one(self):
        self.discount(percent=10)
        self.platform(50, is_active=False)
        self.assertEqual(read(self.offer)[0], 10)


class EndTimeTests(PlatformPriceBase):
    def setUp(self):
        super().setUp()
        now = timezone.now()
        self.soon = now + timedelta(days=1)
        self.later = now + timedelta(days=2)

    def test_tie_takes_the_seller_end(self):
        self.discount(percent=10, ends_at=self.later)
        self.platform(10, ends_at=self.soon)
        self.assertEqual(read(self.offer), (10, self.later))

    def test_platform_end_when_platform_wins(self):
        self.discount(percent=10, ends_at=self.later)
        self.platform(30, ends_at=self.soon)
        self.assertEqual(read(self.offer), (30, self.soon))

    def test_seller_end_when_seller_wins(self):
        self.discount(percent=30, ends_at=self.later)
        self.platform(10, ends_at=self.soon)
        self.assertEqual(read(self.offer), (30, self.later))

    def test_open_ended_winner_has_no_end(self):
        self.discount(percent=30)
        self.platform(10, ends_at=self.soon)
        self.assertEqual(read(self.offer), (30, None))

    def test_platform_alone_has_its_end(self):
        self.platform(10, ends_at=self.soon)
        self.assertEqual(read(self.offer), (10, self.soon))

    def test_seller_alone_has_its_end(self):
        self.discount(percent=10, ends_at=self.later)
        self.assertEqual(read(self.offer), (10, self.later))

    def test_open_ended_platform_comes_first_on_equal_percent(self):
        self.platform(10, ends_at=self.soon)
        self.platform(10)
        self.assertEqual(read(self.offer), (10, None))

    def test_longer_platform_end_comes_first_on_equal_percent(self):
        self.platform(10, ends_at=self.soon)
        self.platform(10, ends_at=self.later)
        self.assertEqual(read(self.offer), (10, self.later))


class TargetTests(PlatformPriceBase):
    def test_product_target_hits_only_that_product(self):
        other = self.offer_of(self.store, self.owner, "Other")
        self.platform(10, Target.PRODUCT, catalog_product=self.product)
        self.assertEqual(read(self.offer)[0], 10)
        self.assertIsNone(read(other)[0])

    def test_category_target_hits_products_in_it(self):
        other = self.offer_of(self.store, self.owner, "Other")
        shelf = self.category("shelf")
        self.put_in(shelf)
        self.platform(10, Target.CATEGORY, category=shelf)
        self.assertEqual(read(self.offer)[0], 10)
        self.assertIsNone(read(other)[0])

    def test_parent_category_covers_the_subcategory(self):
        parent = self.category("parent")
        child = self.category("child", parent)
        self.put_in(child)
        self.platform(10, Target.CATEGORY, category=parent)
        self.assertEqual(read(self.offer)[0], 10)

    def test_child_category_does_not_cover_the_parent(self):
        parent = self.category("parent")
        child = self.category("child", parent)
        self.put_in(parent)
        self.platform(10, Target.CATEGORY, category=child)
        self.assertIsNone(read(self.offer)[0])

    def test_sibling_category_gives_nothing(self):
        self.put_in(self.category("one"))
        self.platform(10, Target.CATEGORY, category=self.category("two"))
        self.assertIsNone(read(self.offer)[0])

    def test_product_without_category_gets_no_category_discount(self):
        self.platform(10, Target.CATEGORY, category=self.category("one"))
        self.assertIsNone(read(self.offer)[0])

    def test_root_category_covers_the_deepest_level(self):
        chain = []
        for number in range(Category.MAX_DEPTH):
            parent = chain[-1] if chain else None
            chain.append(self.category(f"level{number}", parent))
        self.put_in(chain[-1])
        self.platform(10, Target.CATEGORY, category=chain[0])
        self.assertEqual(read(self.offer)[0], 10)