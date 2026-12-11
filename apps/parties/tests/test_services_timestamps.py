import datetime

from django.test import TestCase
from django.utils import timezone

from apps.access.factories import make_store
from apps.parties import services
from apps.parties.models import Party

from .base import make_party


class PartyUpdatedAtTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.old = timezone.now() - datetime.timedelta(days=1)

    def make(self, **extra):
        party = make_party(self.store, "Ali", **extra)
        Party.objects.filter(pk=party.pk).update(updated_at=self.old)
        return party

    def stored(self, party):
        return Party.objects.get(pk=party.pk).updated_at

    def test_real_update_moves_updated_at(self):
        party = self.make()
        services.update_party(
            actor=self.owner, party=party, data={"name": "Bob"}
        )
        self.assertGreater(self.stored(party), self.old)

    def test_same_values_keep_updated_at(self):
        party = self.make()
        services.update_party(
            actor=self.owner, party=party, data={"name": "Ali"}
        )
        self.assertEqual(self.stored(party), self.old)

    def test_deactivating_moves_updated_at(self):
        party = self.make()
        services.set_party_active(
            actor=self.owner, party=party, is_active=False
        )
        self.assertGreater(self.stored(party), self.old)

    def test_activating_moves_updated_at(self):
        party = self.make(is_active=False)
        services.set_party_active(
            actor=self.owner, party=party, is_active=True
        )
        self.assertGreater(self.stored(party), self.old)