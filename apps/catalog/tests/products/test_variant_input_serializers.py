from django.test import TestCase

from apps.catalog.factories import make_attribute, make_option
from apps.catalog.products.variant_input_serializers import (
    VariantCreateSerializer,
    VariantOptionsSerializer,
    VariantUpdateSerializer,
)


class VariantCreateSerializerTests(TestCase):
    def test_accepts_name_only(self):
        s = VariantCreateSerializer(data={"name": "Red"})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["name"], "Red")

    def test_accepts_options_only(self):
        attribute = make_attribute()
        option = make_option(attribute)
        s = VariantCreateSerializer(
            data={"options": {str(attribute.id): option.id}}
        )
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["options"], {attribute: option})
        self.assertEqual(s.validated_data["name"], "")

    def test_options_default_to_empty_dict(self):
        s = VariantCreateSerializer(data={"name": "Red"})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["options"], {})

    def test_rejects_no_name_and_no_options(self):
        s = VariantCreateSerializer(data={})
        self.assertFalse(s.is_valid())
        self.assertIn("non_field_errors", s.errors)

    def test_rejects_blank_name_without_options(self):
        s = VariantCreateSerializer(data={"name": "   ", "options": {}})
        self.assertFalse(s.is_valid())
        self.assertIn("non_field_errors", s.errors)

    def test_rejects_unknown_field(self):
        s = VariantCreateSerializer(data={"name": "Red", "foo": 1})
        self.assertFalse(s.is_valid())
        self.assertIn("foo", s.errors)


class OptionsFieldTests(TestCase):
    def _check(self, options):
        return VariantOptionsSerializer(data={"options": options})

    def test_converts_ids_to_objects(self):
        color = make_attribute()
        storage = make_attribute()
        red = make_option(color)
        gb128 = make_option(storage)
        s = self._check({str(color.id): red.id, str(storage.id): gb128.id})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(
            s.validated_data["options"], {color: red, storage: gb128}
        )

    def test_allows_empty_dict(self):
        s = self._check({})
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data["options"], {})

    def test_requires_options_key(self):
        s = VariantOptionsSerializer(data={})
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)

    def test_rejects_non_dict(self):
        s = self._check([1, 2])
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)

    def test_rejects_non_numeric_key(self):
        option = make_option(make_attribute())
        s = self._check({"abc": option.id})
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)

    def test_rejects_non_numeric_value(self):
        attribute = make_attribute()
        s = self._check({str(attribute.id): "x"})
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)

    def test_rejects_bool_value(self):
        attribute = make_attribute()
        s = self._check({str(attribute.id): True})
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)

    def test_rejects_unknown_attribute(self):
        option = make_option(make_attribute())
        s = self._check({"999999": option.id})
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)

    def test_rejects_unknown_option(self):
        attribute = make_attribute()
        s = self._check({str(attribute.id): 999999})
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)

    def test_rejects_id_out_of_range(self):
        attribute = make_attribute()
        option = make_option(attribute)
        big = 2**31
        self.assertFalse(self._check({str(big): option.id}).is_valid())
        self.assertFalse(self._check({str(attribute.id): big}).is_valid())

    def test_rejects_duplicate_attribute(self):
        attribute = make_attribute()
        option = make_option(attribute)
        s = self._check({str(attribute.id): option.id, f"0{attribute.id}": option.id})
        self.assertFalse(s.is_valid())
        self.assertIn("options", s.errors)


class VariantUpdateSerializerTests(TestCase):
    def test_accepts_name_and_is_active(self):
        s = VariantUpdateSerializer(
            data={"name": "Blue", "is_active": False}, partial=True
        )
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data, {"name": "Blue", "is_active": False})

    def test_empty_body_is_valid_in_partial_mode(self):
        s = VariantUpdateSerializer(data={}, partial=True)
        self.assertTrue(s.is_valid(), s.errors)
        self.assertEqual(s.validated_data, {})

    def test_rejects_unknown_field(self):
        s = VariantUpdateSerializer(data={"is_default": True}, partial=True)
        self.assertFalse(s.is_valid())
        self.assertIn("is_default", s.errors)