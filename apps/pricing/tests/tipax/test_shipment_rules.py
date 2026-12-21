"""Pure rules of a Tipax shipment (no database, no network)."""

import json
from decimal import Decimal

from django.test import SimpleTestCase

from apps.pricing.shipping.tipax import shipment_rules as rules
from apps.pricing.shipping.tipax.errors import TipaxBadResponseError

D = Decimal
PERSIAN_MOBILE = (
    "\u06f0\u06f9\u06f1\u06f2\u06f3\u06f4\u06f5\u06f6\u06f7\u06f8\u06f9"
)


def item(**changes):
    values = {
        "name": "A",
        "weight_grams": 250,
        "length_mm": 300,
        "width_mm": 100,
        "height_mm": 50,
        "quantity": D("2"),
        "line_total": 400000,
    }
    values.update(changes)
    return values


def second(**changes):
    values = {
        "name": "B",
        "weight_grams": 1000,
        "length_mm": 200,
        "width_mm": 150,
        "height_mm": 20,
        "quantity": D("1"),
        "line_total": 250000,
    }
    values.update(changes)
    return item(**values)


class WeightTests(SimpleTestCase):
    def test_two_items(self):
        weight = rules.package_weight([item(), second()])
        self.assertEqual(weight, D("1.500"))
        self.assertEqual(str(weight), "1.500")

    def test_half_up(self):
        weight = rules.package_weight(
            [item(weight_grams=5, quantity=D("0.5"))]
        )
        self.assertEqual(str(weight), "0.003")

    def test_integer_quantity(self):
        weight = rules.package_weight(
            [item(weight_grams=100, quantity=3)]
        )
        self.assertEqual(str(weight), "0.300")

    def test_zero_after_rounding_rejected(self):
        with self.assertRaises(rules.ShipmentRuleError):
            rules.package_weight(
                [item(weight_grams=1, quantity=D("0.001"))]
            )

    def test_missing_weight_rejected(self):
        with self.assertRaises(rules.ShipmentRuleError):
            rules.package_weight([item(weight_grams=None)])

    def test_one_missing_among_two_rejected(self):
        with self.assertRaises(rules.ShipmentRuleError):
            rules.package_weight([item(), second(weight_grams=None)])


class SizeTests(SimpleTestCase):
    def test_biggest_length_and_width_sum_of_height(self):
        size = rules.package_size([item(), second()])
        self.assertEqual(
            size,
            {
                "length": D("30.0"),
                "width": D("15.0"),
                "height": D("12.0"),
            },
        )
        self.assertEqual(str(size["height"]), "12.0")

    def test_missing_height_is_dropped(self):
        size = rules.package_size([item(), second(height_mm=None)])
        self.assertIsNone(size["height"])
        self.assertEqual(size["length"], D("30.0"))

    def test_height_half_up(self):
        size = rules.package_size(
            [item(height_mm=1, quantity=D("0.5"))]
        )
        self.assertEqual(size["height"], D("0.1"))

    def test_tiny_height_is_dropped(self):
        size = rules.package_size(
            [item(height_mm=1, quantity=D("0.001"))]
        )
        self.assertIsNone(size["height"])

    def test_missing_length_rejected(self):
        with self.assertRaises(rules.ShipmentRuleError):
            rules.package_size([item(), second(length_mm=None)])

    def test_missing_width_rejected(self):
        with self.assertRaises(rules.ShipmentRuleError):
            rules.package_size([item(width_mm=None)])


class PackageDataTests(SimpleTestCase):
    def test_value_is_sum_of_line_totals(self):
        value = rules.package_value([item(), second()])
        self.assertEqual(value, 650000)
        self.assertIsInstance(value, int)

    def test_all_parts(self):
        data = rules.package_data([item(), second()])
        self.assertEqual(
            data,
            {
                "weight": D("1.500"),
                "length": D("30.0"),
                "width": D("15.0"),
                "height": D("12.0"),
                "value": 650000,
            },
        )

    def test_empty_rejected(self):
        with self.assertRaises(rules.ShipmentRuleError):
            rules.package_data([])

    def test_error_carries_message(self):
        error = rules.ShipmentRuleError("x")
        self.assertEqual(error.message, "x")
        self.assertEqual(str(error), "x")


class TraceCodeTests(SimpleTestCase):
    def test_format(self):
        code = rules.secondary_trace_code(12, 3, 1)
        self.assertEqual(code, "bk-12-3-1")

    def test_other_values(self):
        code = rules.secondary_trace_code(7, 41, 5)
        self.assertEqual(code, "bk-7-41-5")

    def test_bad_values_rejected(self):
        for bad in (0, -1, "1", True, None, 1.0):
            for args in ((bad, 3, 1), (12, bad, 1), (12, 3, bad)):
                with self.subTest(args=args):
                    with self.assertRaises(ValueError):
                        rules.secondary_trace_code(*args)


class MobileTests(SimpleTestCase):
    def pick(self, *candidates):
        return rules.pick_mobile(*candidates, label="x")

    def test_first_valid_wins(self):
        result = self.pick("09121111111", "09122222222")
        self.assertEqual(result, "09121111111")

    def test_skips_landline(self):
        result = self.pick("021123456", "+989121234567")
        self.assertEqual(result, "09121234567")

    def test_skips_empty_and_none(self):
        self.assertEqual(self.pick(None, "", "9121234567"), "09121234567")

    def test_persian_digits(self):
        self.assertEqual(self.pick(PERSIAN_MOBILE), "09123456789")

    def test_prefix_98(self):
        self.assertEqual(self.pick("989121234567"), "09121234567")

    def test_none_valid_rejected(self):
        for candidates in (
            ("021123456", "0211234"),
            (None, ""),
            (),
            ("0912123456",),
        ):
            with self.subTest(candidates=candidates):
                with self.assertRaises(rules.ShipmentRuleError):
                    self.pick(*candidates)


class CoordinateTests(SimpleTestCase):
    def test_valid_latitudes(self):
        for raw, text in (
            ("35.7001", "35.7001"),
            ("-12", "-12"),
            (" 35.7 ", "35.7"),
            ("90", "90"),
            ("-90", "-90"),
            ("0", "0"),
            (35.5, "35.5"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(rules.clean_latitude(raw), text)

    def test_valid_longitudes(self):
        for raw in ("51.4002", "180", "-180", "0"):
            with self.subTest(raw=raw):
                self.assertEqual(rules.clean_longitude(raw), raw)

    def test_bad_latitudes(self):
        bad = (
            "", "   ", None, "abc", "1e1", "90.1", "-91", "35.", ".5",
            "NaN", "+35", "35,5", "1234", True, "\u0663\u0665",
        )
        for raw in bad:
            with self.subTest(raw=raw):
                with self.assertRaises(rules.ShipmentRuleError):
                    rules.clean_latitude(raw)

    def test_bad_longitudes(self):
        for raw in ("181", "-180.5", "abc", None, "", "1e2"):
            with self.subTest(raw=raw):
                with self.assertRaises(rules.ShipmentRuleError):
                    rules.clean_longitude(raw)

    def test_latitude_limit_is_90_not_180(self):
        self.assertEqual(rules.clean_longitude("120"), "120")
        with self.assertRaises(rules.ShipmentRuleError):
            rules.clean_latitude("120")


def parts(**changes):
    values = {
        "trace_code": "bk-12-3-1",
        "success_url": "https://example.com/ok",
        "failure_url": "https://example.com/no",
        "origin": {
            "city_id": 1262,
            "name": "Shop Name",
            "mobile": "09121111111",
            "address": "Origin St 5",
            "latitude": "35.7001",
            "longitude": "51.4002",
        },
        "destination": {
            "city_id": 1565,
            "name": "Maryam",
            "mobile": "09122222222",
            "address": "Dest St 9",
        },
        "parcel": {
            "weight": D("1.500"),
            "length": D("30.0"),
            "width": D("15.0"),
            "height": D("12.0"),
            "value": 650000,
        },
        "options": {
            "service_id": 7,
            "payment_type": 80,
            "pickup_type": 2,
            "distribution_type": 3,
            "package_content_id": 11,
            "pack_type": 4,
        },
    }
    values.update(changes)
    return values


class BuildOrderTests(SimpleTestCase):
    def test_exact_body(self):
        body = rules.build_order(**parts())
        origin = {
            "beneficiary": {
                "fullName": "Shop Name",
                "mobile": "09121111111",
            },
            "cityId": 1262,
            "fullAddress": "Origin St 5",
            "latitude": "35.7001",
            "longitude": "51.4002",
        }
        destination = {
            "beneficiary": {
                "fullName": "Maryam",
                "mobile": "09122222222",
            },
            "cityId": 1565,
            "fullAddress": "Dest St 9",
        }
        package = {
            "origin": origin,
            "destination": destination,
            "weight": 1.5,
            "packageValue": 650000,
            "length": 30.0,
            "width": 15.0,
            "height": 12.0,
            "serviceId": 7,
            "paymentType": 80,
            "pickupType": 2,
            "distributionType": 3,
            "cod": 0,
            "cashAmount": 0,
            "payInPlaceAmount": 0,
            "bubbleWrapAmount": 0,
            "glueAmount": 0,
            "salaryAmount": 0,
            "enableLabelPrivacy": False,
            "packageContentId": 11,
            "packType": 4,
        }
        self.assertEqual(
            body,
            {
                "secondaryTraceCode": "bk-12-3-1",
                "successCallbackUrl": "https://example.com/ok",
                "failureCallbackUrl": "https://example.com/no",
                "packages": [package],
            },
        )

    def test_types(self):
        package = rules.build_order(**parts())["packages"][0]
        self.assertIs(package["enableLabelPrivacy"], False)
        for key in ("weight", "length", "width", "height"):
            self.assertIsInstance(package[key], float, key)

    def test_body_is_json_ready(self):
        text = json.dumps(rules.build_order(**parts()))
        self.assertIn('"secondaryTraceCode": "bk-12-3-1"', text)

    def test_no_height_key_when_none(self):
        parcel = dict(parts()["parcel"], height=None)
        body = rules.build_order(**parts(parcel=parcel))
        self.assertNotIn("height", body["packages"][0])


def answer(code="T-100", correlation="corr-9"):
    data = {"trackingCodesWithTitles": [{"trackingCode": code}]}
    if correlation is not None:
        data["correlationId"] = correlation
    return data


class RegisterAnswerTests(SimpleTestCase):
    def test_good_answer(self):
        result = rules.read_register_answer(answer())
        self.assertEqual(result, ("T-100", "corr-9"))

    def test_number_code_becomes_text(self):
        result = rules.read_register_answer(answer(code=12345))
        self.assertEqual(result, ("12345", "corr-9"))

    def test_code_is_trimmed(self):
        result = rules.read_register_answer(answer(code=" T-5 "))
        self.assertEqual(result[0], "T-5")

    def test_missing_or_odd_correlation_is_empty(self):
        for value in (None, ["x"], {"a": 1}, True):
            with self.subTest(value=value):
                data = answer(correlation=None)
                data["correlationId"] = value
                result = rules.read_register_answer(data)
                self.assertEqual(result, ("T-100", ""))
        data = answer(correlation=None)
        self.assertEqual(
            rules.read_register_answer(data), ("T-100", "")
        )

    def test_long_correlation_is_cut(self):
        data = answer(correlation="c" * 150)
        result = rules.read_register_answer(data)
        self.assertEqual(result[1], "c" * 100)

    def test_code_of_64_chars_is_allowed(self):
        result = rules.read_register_answer(answer(code="t" * 64))
        self.assertEqual(result[0], "t" * 64)

    def test_bad_answers_rejected(self):
        bad = [
            None,
            [],
            "x",
            {},
            {"trackingCodesWithTitles": None},
            {"trackingCodesWithTitles": "T-1"},
            {"trackingCodesWithTitles": []},
            {"trackingCodesWithTitles": ["T-1"]},
            {"trackingCodesWithTitles": [{"trackingCode": "A"}] * 2},
            answer(code=None),
            answer(code=""),
            answer(code="   "),
            answer(code=True),
            answer(code=["T-1"]),
            answer(code="t" * 65),
        ]
        for data in bad:
            with self.subTest(data=data):
                with self.assertRaises(TipaxBadResponseError):
                    rules.read_register_answer(data)