"""The content manager preset cannot manage platform discounts."""
from django.test import SimpleTestCase

from apps.access.registry.presets import PLATFORM_PRESETS

NAME = (
    "\u0645\u062f\u06cc\u0631 \u0645\u062d\u062a\u0648\u0627 "
    "\u0648 \u06a9\u0627\u062a\u0627\u0644\u0648\u06af"
)
VIEW = "platform.marketing.discount.view"
MANAGE = "platform.marketing.discount.manage"


class DiscountPresetTests(SimpleTestCase):
    def test_content_manager_can_only_view_discounts(self):
        roles = {role.name: role for role in PLATFORM_PRESETS}
        role = roles[NAME]
        self.assertIn(VIEW, role.codes)
        self.assertNotIn(MANAGE, role.codes)

    def test_some_preset_can_manage_discounts(self):
        managers = [r for r in PLATFORM_PRESETS if MANAGE in r.codes]
        self.assertTrue(managers)