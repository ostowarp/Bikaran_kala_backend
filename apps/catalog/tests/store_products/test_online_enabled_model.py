from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.access.factories import make_store
from apps.catalog.factories import make_product, make_variant
from apps.catalog.models import StoreProduct


class OnlineEnabledModelTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def make_offer(self, **kwargs):
        variant = make_variant(make_product())
        return StoreProduct.objects.create(
            store=self.store, variant=variant, created_by=self.owner, **kwargs
        )

    def test_default_is_off(self):
        offer = self.make_offer()
        self.assertFalse(offer.online_enabled)
        offer.refresh_from_db()
        self.assertFalse(offer.online_enabled)

    def test_can_be_enabled_and_saved(self):
        offer = self.make_offer(online_enabled=True)
        offer.refresh_from_db()
        self.assertTrue(offer.online_enabled)

    def test_filter_returns_only_enabled(self):
        self.make_offer()
        on = self.make_offer(online_enabled=True)
        found = list(StoreProduct.objects.filter(online_enabled=True))
        self.assertEqual([item.pk for item in found], [on.pk])

    def test_null_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.make_offer(online_enabled=None)