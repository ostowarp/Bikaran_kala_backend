from django.test import TestCase

from apps.catalog.factories import make_barcode, make_product
from apps.catalog.products.barcode_input_serializers import (
    BarcodeCreateSerializer,
    VariantBarcodeSerializer,
)

CODE = "6260000000011"


class BarcodeCreateSerializerTests(TestCase):
    def test_valid_code(self):
        serializer = BarcodeCreateSerializer(data={"code": CODE})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {"code": CODE})

    def test_code_required(self):
        serializer = BarcodeCreateSerializer(data={})
        self.assertFalse(serializer.is_valid())
        self.assertIn("code", serializer.errors)

    def test_blank_code_rejected(self):
        serializer = BarcodeCreateSerializer(data={"code": "   "})
        self.assertFalse(serializer.is_valid())
        self.assertIn("code", serializer.errors)

    def test_number_instead_of_string_rejected(self):
        serializer = BarcodeCreateSerializer(data={"code": 6260000000011})
        self.assertFalse(serializer.is_valid())
        self.assertIn("code", serializer.errors)

    def test_too_long_code_rejected(self):
        serializer = BarcodeCreateSerializer(data={"code": "1" * 51})
        self.assertFalse(serializer.is_valid())
        self.assertIn("code", serializer.errors)

    def test_inner_spaces_are_kept_for_the_service(self):
        serializer = BarcodeCreateSerializer(data={"code": " 6260 0000 00011 "})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data["code"], "6260 0000 00011")

    def test_extra_field_rejected(self):
        serializer = BarcodeCreateSerializer(data={"code": CODE, "other": 1})
        self.assertFalse(serializer.is_valid())
        self.assertIn("other", serializer.errors)


class VariantBarcodeSerializerTests(TestCase):
    def setUp(self):
        self.barcode = make_barcode(make_product())

    def test_code_only(self):
        serializer = VariantBarcodeSerializer(data={"code": CODE})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data, {"code": CODE, "is_primary": False}
        )

    def test_code_with_primary(self):
        serializer = VariantBarcodeSerializer(
            data={"code": CODE, "is_primary": True}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertIs(serializer.validated_data["is_primary"], True)

    def test_barcode_id_resolves_to_barcode(self):
        serializer = VariantBarcodeSerializer(
            data={"barcode_id": self.barcode.pk}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(
            serializer.validated_data,
            {"barcode": self.barcode, "is_primary": False},
        )

    def test_neither_code_nor_barcode_rejected(self):
        serializer = VariantBarcodeSerializer(data={"is_primary": True})
        self.assertFalse(serializer.is_valid())
        self.assertIn("non_field_errors", serializer.errors)

    def test_both_code_and_barcode_rejected(self):
        serializer = VariantBarcodeSerializer(
            data={"code": CODE, "barcode_id": self.barcode.pk}
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("non_field_errors", serializer.errors)

    def test_unknown_barcode_id_rejected(self):
        serializer = VariantBarcodeSerializer(data={"barcode_id": 999999})
        self.assertFalse(serializer.is_valid())
        self.assertIn("barcode_id", serializer.errors)

    def test_bad_barcode_id_types_rejected(self):
        for value in ("abc", True, None):
            with self.subTest(value=value):
                serializer = VariantBarcodeSerializer(data={"barcode_id": value})
                self.assertFalse(serializer.is_valid())
                self.assertIn("barcode_id", serializer.errors)

    def test_bad_is_primary_rejected(self):
        serializer = VariantBarcodeSerializer(
            data={"code": CODE, "is_primary": "maybe"}
        )
        self.assertFalse(serializer.is_valid())
        self.assertIn("is_primary", serializer.errors)

    def test_extra_field_rejected(self):
        serializer = VariantBarcodeSerializer(data={"code": CODE, "other": 1})
        self.assertFalse(serializer.is_valid())
        self.assertIn("other", serializer.errors)

    def test_number_instead_of_string_code_rejected(self):
        serializer = VariantBarcodeSerializer(data={"code": 6260000000011})
        self.assertFalse(serializer.is_valid())
        self.assertIn("code", serializer.errors)