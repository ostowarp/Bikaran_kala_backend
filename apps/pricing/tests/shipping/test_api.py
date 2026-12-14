from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.catalog.factories import client_for, items, make_staff
from apps.pricing.models import ShippingRate
from apps.pricing.shipping.services import AMOUNT_LIMIT
from apps.pricing.tests.shipping.base import (
    ALBORZ,
    FARS,
    KARAJ,
    SHIRAZ,
    SHIRAZ_ARABIC,
    make_rate,
)

VIEW = "platform.settings.setting.view"
MANAGE = "platform.settings.shipping.manage"


def error_code(response):
    return response.data["error"]["code"]


class ShippingApiBase(TestCase):
    def setUp(self):
        self.writer_user = make_staff([MANAGE])
        self.writer = client_for(self.writer_user)
        self.reader = client_for(make_staff([VIEW]))
        self.nobody = client_for(make_staff([]))
        self.list_url = reverse("shipping-rate-list")

    def detail_url(self, rate_id):
        return reverse("shipping-rate-detail", args=[rate_id])


class ShippingRateListApiTests(ShippingApiBase):
    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.list_url)
        self.assertIn(response.status_code, (401, 403))

    def test_list_requires_view_permission(self):
        self.assertEqual(self.nobody.get(self.list_url).status_code, 403)

    def test_manage_permission_includes_view(self):
        self.assertEqual(self.writer.get(self.list_url).status_code, 200)

    def test_list_is_newest_first(self):
        first = make_rate(1, destination_province=ALBORZ)
        second = make_rate(2, destination_province=FARS)
        response = self.reader.get(self.list_url)
        ids = [row["id"] for row in items(response)]
        self.assertEqual(ids, [second.pk, first.pk])

    def test_list_filters_by_is_active(self):
        make_rate(1, destination_province=ALBORZ)
        off = make_rate(2, destination_province=FARS, is_active=False)
        response = self.reader.get(self.list_url + "?is_active=false")
        ids = [row["id"] for row in items(response)]
        self.assertEqual(ids, [off.pk])

    def test_invalid_is_active_returns_400(self):
        response = self.reader.get(self.list_url + "?is_active=maybe")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")

    def test_row_has_the_expected_fields(self):
        make_rate(5, destination_province=ALBORZ)
        row = items(self.reader.get(self.list_url))[0]
        self.assertEqual(
            set(row),
            {
                "id",
                "origin_province",
                "origin_city",
                "destination_province",
                "destination_city",
                "amount_rial",
                "is_active",
                "created_by",
                "created_at",
                "updated_at",
            },
        )

    def test_delete_on_the_list_is_405(self):
        self.assertEqual(self.writer.delete(self.list_url).status_code, 405)


class ShippingRateCreateApiTests(ShippingApiBase):
    def post(self, data, client=None):
        return (client or self.writer).post(
            self.list_url, data, format="json"
        )

    def test_anonymous_is_rejected(self):
        response = APIClient().post(
            self.list_url, {"amount_rial": 1}, format="json"
        )
        self.assertIn(response.status_code, (401, 403))

    def test_create_requires_manage_permission(self):
        response = self.post({"amount_rial": 1}, client=self.reader)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(ShippingRate.objects.count(), 0)

    def test_create_returns_201_and_the_rate(self):
        response = self.post(
            {
                "origin_province": FARS,
                "destination_province": ALBORZ,
                "destination_city": KARAJ,
                "amount_rial": 150000,
            }
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["amount_rial"], 150000)
        self.assertEqual(response.data["destination_city"], KARAJ)
        self.assertEqual(response.data["origin_city"], "")
        self.assertTrue(response.data["is_active"])
        self.assertEqual(response.data["created_by"], self.writer_user.pk)
        self.assertEqual(ShippingRate.objects.count(), 1)

    def test_amount_only_means_any_route(self):
        response = self.post({"amount_rial": 300000})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["origin_province"], "")
        self.assertEqual(response.data["destination_province"], "")

    def test_zero_amount_is_allowed(self):
        response = self.post({"amount_rial": 0})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["amount_rial"], 0)

    def test_misspelled_field_is_rejected(self):
        response = self.post(
            {"destination_provnce": ALBORZ, "amount_rial": 1}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ShippingRate.objects.count(), 0)

    def test_negative_amount_is_rejected(self):
        self.assertEqual(self.post({"amount_rial": -1}).status_code, 400)

    def test_missing_amount_is_rejected(self):
        response = self.post({"destination_province": ALBORZ})
        self.assertEqual(response.status_code, 400)

    def test_amount_over_the_limit_is_rejected(self):
        response = self.post({"amount_rial": AMOUNT_LIMIT + 1})
        self.assertEqual(response.status_code, 400)

    def test_city_without_province_is_rejected(self):
        response = self.post(
            {"destination_city": KARAJ, "amount_rial": 1}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(ShippingRate.objects.count(), 0)

    def test_active_duplicate_is_rejected(self):
        self.post({"destination_province": ALBORZ, "amount_rial": 1})
        response = self.post(
            {"destination_province": ALBORZ, "amount_rial": 2}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(error_code(response), "pricing_validation_error")
        self.assertEqual(ShippingRate.objects.count(), 1)

    def test_inactive_duplicate_is_allowed(self):
        self.post({"destination_province": ALBORZ, "amount_rial": 1})
        response = self.post(
            {
                "destination_province": ALBORZ,
                "amount_rial": 2,
                "is_active": False,
            }
        )
        self.assertEqual(response.status_code, 201)

    def test_multipart_is_unsupported(self):
        response = self.writer.post(
            self.list_url, {"amount_rial": 1}, format="multipart"
        )
        self.assertEqual(response.status_code, 415)

    def test_places_are_normalized(self):
        response = self.post(
            {
                "destination_province": FARS,
                "destination_city": SHIRAZ_ARABIC,
                "amount_rial": 1,
            }
        )
        self.assertEqual(response.data["destination_city"], SHIRAZ)


class ShippingRateDetailApiTests(ShippingApiBase):
    def setUp(self):
        super().setUp()
        self.rate = make_rate(100000, destination_province=ALBORZ)
        self.url = self.detail_url(self.rate.pk)

    def patch(self, data, client=None, url=None):
        return (client or self.writer).patch(
            url or self.url, data, format="json"
        )

    def test_anonymous_is_rejected(self):
        response = APIClient().get(self.url)
        self.assertIn(response.status_code, (401, 403))

    def test_get_requires_view_permission(self):
        self.assertEqual(self.nobody.get(self.url).status_code, 403)

    def test_get_returns_the_rate(self):
        response = self.reader.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.rate.pk)
        self.assertEqual(response.data["amount_rial"], 100000)

    def test_get_missing_rate_returns_404(self):
        response = self.reader.get(self.detail_url(999999))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(error_code(response), "shipping_rate_not_found")

    def test_patch_changes_the_amount(self):
        response = self.patch({"amount_rial": 250000})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["amount_rial"], 250000)
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.amount_rial, 250000)

    def test_patch_deactivates_the_rate(self):
        response = self.patch({"is_active": False})
        self.assertEqual(response.status_code, 200)
        self.rate.refresh_from_db()
        self.assertFalse(self.rate.is_active)

    def test_patch_requires_manage_permission(self):
        response = self.patch({"amount_rial": 1}, client=self.reader)
        self.assertEqual(response.status_code, 403)
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.amount_rial, 100000)

    def test_patch_of_missing_rate_without_permission_is_403(self):
        response = self.patch(
            {"amount_rial": 1},
            client=self.reader,
            url=self.detail_url(999999),
        )
        self.assertEqual(response.status_code, 403)

    def test_patch_of_missing_rate_returns_404(self):
        response = self.patch(
            {"amount_rial": 1}, url=self.detail_url(999999)
        )
        self.assertEqual(response.status_code, 404)

    def test_place_fields_cannot_be_patched(self):
        fields = [
            "origin_province",
            "origin_city",
            "destination_province",
            "destination_city",
        ]
        for field in fields:
            with self.subTest(field=field):
                response = self.patch({field: FARS})
                self.assertEqual(response.status_code, 400)
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.destination_province, ALBORZ)

    def test_unknown_field_is_rejected(self):
        self.assertEqual(self.patch({"colour": "red"}).status_code, 400)

    def test_negative_amount_is_rejected(self):
        self.assertEqual(self.patch({"amount_rial": -1}).status_code, 400)

    def test_is_active_must_be_a_bool(self):
        self.assertEqual(self.patch({"is_active": "maybe"}).status_code, 400)

    def test_reactivating_next_to_an_active_duplicate_is_400(self):
        old = make_rate(5, destination_province=ALBORZ, is_active=False)
        response = self.patch(
            {"is_active": True}, url=self.detail_url(old.pk)
        )
        self.assertEqual(response.status_code, 400)
        old.refresh_from_db()
        self.assertFalse(old.is_active)

    def test_empty_patch_changes_nothing(self):
        response = self.patch({})
        self.assertEqual(response.status_code, 200)
        self.rate.refresh_from_db()
        self.assertEqual(self.rate.amount_rial, 100000)

    def test_delete_is_405(self):
        self.assertEqual(self.writer.delete(self.url).status_code, 405)
        self.assertTrue(ShippingRate.objects.filter(pk=self.rate.pk).exists())

    def test_put_is_405(self):
        response = self.writer.put(self.url, {"amount_rial": 1}, format="json")
        self.assertEqual(response.status_code, 405)

    def test_post_on_detail_is_405(self):
        response = self.writer.post(
            self.url, {"amount_rial": 1}, format="json"
        )
        self.assertEqual(response.status_code, 405)