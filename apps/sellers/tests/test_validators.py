from django.test import SimpleTestCase, TestCase

from apps.access.factories import make_user

from apps.sellers.models import Seller, SellerLegalInfo, SellerType
from apps.sellers.validators import (
    is_valid_national_code,
    is_valid_sheba,
    normalize_digits,
    normalize_sheba,
)

VALID_SHEBA = "IR062960000000100324200001"


class NationalCodeTests(SimpleTestCase):
    def test_valid_codes(self):
        self.assertTrue(is_valid_national_code("0084575948"))
        self.assertTrue(is_valid_national_code("0499370899"))

    def test_wrong_checksum(self):
        self.assertFalse(is_valid_national_code("0084575949"))

    def test_all_same_digits_rejected(self):
        self.assertFalse(is_valid_national_code("1111111111"))

    def test_bad_length_or_chars(self):
        self.assertFalse(is_valid_national_code("123"))
        self.assertFalse(is_valid_national_code("abcdefghij"))
        self.assertFalse(is_valid_national_code(None))

    def test_persian_digits_accepted(self):
        self.assertEqual(normalize_digits("۰۴۹۹۳۷۰۸۹۹"), "0499370899")
        self.assertTrue(is_valid_national_code("۰۴۹۹۳۷۰۸۹۹"))


class ShebaTests(SimpleTestCase):
    def test_valid_sheba(self):
        self.assertTrue(is_valid_sheba(VALID_SHEBA))

    def test_wrong_checksum(self):
        self.assertFalse(is_valid_sheba("IR062960000000100324200002"))

    def test_bad_format(self):
        self.assertFalse(is_valid_sheba("IR0629600000001003242000"))
        self.assertFalse(is_valid_sheba("XX062960000000100324200001"))
        self.assertFalse(is_valid_sheba("IR06296000000010032420000A"))
        self.assertFalse(is_valid_sheba(None))

    def test_normalizes_spaces_and_case(self):
        raw = "ir06 2960 0000 0010 0324 2000 01"
        self.assertEqual(normalize_sheba(raw), VALID_SHEBA)
        self.assertTrue(is_valid_sheba(raw))


class LegalInfoModelTests(TestCase):
    def test_legal_info_attached_to_seller(self):
        seller = Seller.objects.create(
            owner=make_user(),
            seller_type=SellerType.PERSONAL,
            name="Test seller",
            phone_number="09121234567",
        )
        info = SellerLegalInfo.objects.create(
            seller=seller,
            national_id="0084575948",
            sheba=VALID_SHEBA,
            account_holder_name="Ali Rezaei",
        )
        self.assertEqual(seller.legal_info, info)