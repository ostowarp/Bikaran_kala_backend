from django.test import SimpleTestCase

from apps.inventory.transfers import rules


class ActorSideTests(SimpleTestCase):
    def test_seller_to_platform_sides(self):
        for action, side in (
            ("approve", "platform"), ("reject", "platform"),
            ("cancel", "seller"), ("ship", "seller"), ("receive", "platform"),
        ):
            with self.subTest(action=action):
                rules.validate_actor_side("seller_to_platform", action, side)

    def test_return_to_seller_sides(self):
        for action, side in (
            ("approve", "platform"), ("reject", "platform"),
            ("cancel", "seller"), ("ship", "platform"), ("receive", "seller"),
        ):
            with self.subTest(action=action):
                rules.validate_actor_side("return_to_seller", action, side)

    def test_wrong_side_rejected(self):
        for kind, sides in rules.ACTION_SIDES.items():
            for action, side in sides.items():
                other = rules.SELLER if side == rules.PLATFORM else rules.PLATFORM
                with self.subTest(kind=kind, action=action):
                    with self.assertRaises(rules.TransferRuleError):
                        rules.validate_actor_side(kind, action, other)

    def test_instant_kind_has_no_actions(self):
        with self.assertRaises(ValueError) as ctx:
            rules.validate_actor_side("seller_internal", "ship", "seller")
        self.assertNotIsInstance(ctx.exception, rules.TransferRuleError)

    def test_unknown_action_is_a_programming_error(self):
        with self.assertRaises(ValueError) as ctx:
            rules.validate_actor_side("seller_to_platform", "bogus", "seller")
        self.assertNotIsInstance(ctx.exception, rules.TransferRuleError)

    def test_unknown_side_is_a_programming_error(self):
        with self.assertRaises(ValueError) as ctx:
            rules.validate_actor_side("seller_to_platform", "ship", "bogus")
        self.assertNotIsInstance(ctx.exception, rules.TransferRuleError)


class TargetStatusTests(SimpleTestCase):
    def test_known_actions(self):
        self.assertEqual(rules.target_status("approve"), "approved")
        self.assertEqual(rules.target_status("reject"), "rejected")
        self.assertEqual(rules.target_status("cancel"), "cancelled")
        self.assertEqual(rules.target_status("ship"), "shipped")
        self.assertEqual(rules.target_status("receive"), "received")

    def test_unknown_action_is_a_programming_error(self):
        with self.assertRaises(ValueError) as ctx:
            rules.target_status("bogus")
        self.assertNotIsInstance(ctx.exception, rules.TransferRuleError)