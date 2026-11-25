from django.test import TestCase

from apps.catalog.factories import make_attribute, make_option
from apps.catalog.models import Attribute
from apps.catalog.products.spec_input_serializers import SpecsSerializer

Kind = Attribute.ValueType


def _run(data):
    return SpecsSerializer(data=data)


class SpecsSerializerTests(TestCase):
    def test_select_option_resolved(self):
        attribute = make_attribute(value_type=Kind.SELECT)
        option = make_option(attribute)
        serializer = _run({"specs": {str(attribute.pk): option.pk}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["specs"], {attribute: option})

    def test_color_option_resolved(self):
        attribute = make_attribute(value_type=Kind.COLOR)
        option = make_option(attribute)
        serializer = _run({"specs": {str(attribute.pk): option.pk}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["specs"], {attribute: option})

    def test_multi_select_list_resolved(self):
        attribute = make_attribute(value_type=Kind.MULTI_SELECT)
        first = make_option(attribute)
        second = make_option(attribute)
        serializer = _run({"specs": {str(attribute.pk): [first.pk, second.pk]}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["specs"], {attribute: [first, second]}
        )

    def test_number_accepts_int_and_float(self):
        whole = make_attribute(value_type=Kind.NUMBER)
        fraction = make_attribute(value_type=Kind.NUMBER)
        serializer = _run({"specs": {str(whole.pk): 5, str(fraction.pk): 6.7}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["specs"], {whole: 5, fraction: 6.7}
        )

    def test_number_rejects_string(self):
        attribute = make_attribute(value_type=Kind.NUMBER)
        serializer = _run({"specs": {str(attribute.pk): "6.7"}})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_number_rejects_bool(self):
        attribute = make_attribute(value_type=Kind.NUMBER)
        serializer = _run({"specs": {str(attribute.pk): True}})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_boolean_and_text_pass_through(self):
        flag = make_attribute(value_type=Kind.BOOLEAN)
        note = make_attribute(value_type=Kind.TEXT)
        serializer = _run({"specs": {str(flag.pk): True, str(note.pk): "hello"}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["specs"], {flag: True, note: "hello"}
        )

    def test_null_passes_for_every_type(self):
        attributes = [make_attribute(value_type=kind) for kind in Kind.values]
        serializer = _run({"specs": {str(a.pk): None for a in attributes}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data["specs"], {a: None for a in attributes}
        )

    def test_empty_specs_valid(self):
        serializer = _run({"specs": {}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["specs"], {})

    def test_specs_required(self):
        serializer = _run({})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_not_a_dict_rejected(self):
        serializer = _run({"specs": [1, 2]})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_non_numeric_key_rejected(self):
        serializer = _run({"specs": {"abc": 1}})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_duplicate_key_rejected(self):
        serializer = _run({"specs": {"3": 1, "03": 2}})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_unknown_attribute_rejected(self):
        serializer = _run({"specs": {"999999": 1}})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_out_of_range_attribute_id_rejected(self):
        for key in ("0", "-1", str(2**31)):
            with self.subTest(key=key):
                serializer = _run({"specs": {key: 1}})
                self.assertFalse(serializer.is_valid())
                self.assertIn("specs", serializer.errors)

    def test_select_rejects_non_integer_option(self):
        attribute = make_attribute(value_type=Kind.SELECT)
        for value in ("41", True, 1.5):
            with self.subTest(value=value):
                serializer = _run({"specs": {str(attribute.pk): value}})
                self.assertFalse(serializer.is_valid())
                self.assertIn("specs", serializer.errors)

    def test_select_rejects_unknown_option(self):
        attribute = make_attribute(value_type=Kind.SELECT)
        for option_id in (0, 999999):
            with self.subTest(option_id=option_id):
                serializer = _run({"specs": {str(attribute.pk): option_id}})
                self.assertFalse(serializer.is_valid())
                self.assertIn("specs", serializer.errors)

    def test_multi_select_requires_list(self):
        attribute = make_attribute(value_type=Kind.MULTI_SELECT)
        option = make_option(attribute)
        serializer = _run({"specs": {str(attribute.pk): option.pk}})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_multi_select_rejects_bad_item(self):
        attribute = make_attribute(value_type=Kind.MULTI_SELECT)
        option = make_option(attribute)
        serializer = _run({"specs": {str(attribute.pk): [option.pk, "x"]}})
        self.assertFalse(serializer.is_valid())
        self.assertIn("specs", serializer.errors)

    def test_extra_field_rejected(self):
        serializer = _run({"specs": {}, "other": 1})
        self.assertFalse(serializer.is_valid())
        self.assertIn("other", serializer.errors)

    def test_option_of_other_attribute_passes_serializer(self):
        # this check belongs to the service, not to the serializer
        first = make_attribute(value_type=Kind.SELECT)
        second = make_attribute(value_type=Kind.SELECT)
        foreign = make_option(second)
        serializer = _run({"specs": {str(first.pk): foreign.pk}})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["specs"], {first: foreign})