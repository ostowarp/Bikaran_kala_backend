"""Tests of the size limit of the platform print configuration."""
import unittest

from apps.invoices import rules

SIZE_WORD = "\u062d\u062c\u0645"
UNKNOWN_WORD = "\u06a9\u0644\u06cc\u062f"


def config_of_size(size):
    """A config whose merged JSON is exactly `size` bytes."""
    probe = {"invoice": {"pad": ""}}
    merged = rules.merge_platform_defaults(probe)
    base = rules.config_size_bytes(merged)
    return {"invoice": {"pad": "x" * (size - base)}}


class ConfigSizeBoundaryTests(unittest.TestCase):
    def message_of(self, config):
        with self.assertRaises(rules.InvoiceRuleError) as ctx:
            rules.validate_platform_print_config(config)
        return str(ctx.exception)

    def test_helper_builds_the_exact_size(self):
        limit = rules.MAX_CONFIG_BYTES
        for size in (limit, limit + 1):
            with self.subTest(size=size):
                config = config_of_size(size)
                merged = rules.merge_platform_defaults(config)
                self.assertEqual(rules.config_size_bytes(merged), size)

    def test_exactly_max_bytes_passes_the_size_check(self):
        config = config_of_size(rules.MAX_CONFIG_BYTES)
        message = self.message_of(config)
        self.assertTrue(message.startswith(UNKNOWN_WORD))

    def test_one_byte_above_max_fails_the_size_check(self):
        config = config_of_size(rules.MAX_CONFIG_BYTES + 1)
        message = self.message_of(config)
        self.assertTrue(message.startswith(SIZE_WORD))