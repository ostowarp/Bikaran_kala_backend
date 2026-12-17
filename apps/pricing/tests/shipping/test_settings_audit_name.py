from django.test import TestCase

from apps.access.factories import make_user
from apps.core.models import AuditLog
from apps.pricing.shipping.settings_services import update_shipping_settings

ACTION = "pricing.shipping_settings_updated"


class AuditActionNameTests(TestCase):
    def setUp(self):
        self.actor = make_user()

    def save(self, default, threshold):
        return update_shipping_settings(
            actor=self.actor,
            default_amount_rial=default,
            free_threshold_rial=threshold,
        )

    def test_first_save_is_logged_under_the_fixed_name(self):
        self.save(180000, 4000000)
        rows = AuditLog.objects.filter(action=ACTION)
        self.assertEqual(rows.count(), 1)
        self.assertEqual(rows.get().actor_id, self.actor.pk)

    def test_second_change_is_logged_under_the_same_name(self):
        self.save(180000, 4000000)
        self.save(250000, 4000000)
        rows = AuditLog.objects.filter(action=ACTION)
        self.assertEqual(rows.count(), 2)