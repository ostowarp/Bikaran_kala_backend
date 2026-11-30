from django.test import SimpleTestCase, TestCase
from rest_framework import serializers
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store, make_user
from apps.core.models import AuditLog
from apps.stores.models import Store
from apps.stores.platform_admin.serializers import (
    AdminStoreDetailSerializer,
    AdminStoreListSerializer,
)
from apps.stores.profile import services
from apps.stores.profile.address_rules import clean_place_name, clean_postal_code
from apps.stores.public.serializers import PublicStoreSerializer

LOG_ACTION = "store.profile_updated"
ADDRESS_FIELDS = {"province", "city", "postal_code"}
PERSIAN_ZERO = 0x06F0
ARABIC_ZERO = 0x0660
# حرف‌های عربی با escape نوشته شده‌اند تا ویرایشگر تغییرشان ندهد
ARABIC_YAZD = "\u064a\u0632\u062f"
PERSIAN_YAZD = "\u06cc\u0632\u062f"
ARABIC_KERMAN = "\u0643\u0631\u0645\u0627\u0646"
PERSIAN_KERMAN = "\u06a9\u0631\u0645\u0627\u0646"


def digits(text, zero):
    """رقم‌های انگلیسی را به فارسی (۰۶F۰) یا عربی (۰۶۶۰) برمی‌گرداند."""
    return "".join(chr(zero + int(char)) for char in text)


class AddressRulesTests(SimpleTestCase):
    def test_place_name_trims_and_collapses_spaces(self):
        self.assertEqual(clean_place_name("  تهران   بزرگ "), "تهران بزرگ")

    def test_place_name_converts_arabic_letters(self):
        self.assertEqual(clean_place_name(ARABIC_YAZD), PERSIAN_YAZD)
        self.assertEqual(clean_place_name(ARABIC_KERMAN), PERSIAN_KERMAN)

    def test_place_name_blank_stays_blank(self):
        self.assertEqual(clean_place_name("   "), "")

    def test_postal_code_accepts_ten_ascii_digits(self):
        self.assertEqual(clean_postal_code("1234567890"), "1234567890")

    def test_postal_code_converts_persian_and_arabic_digits(self):
        for zero in (PERSIAN_ZERO, ARABIC_ZERO):
            with self.subTest(zero=zero):
                self.assertEqual(
                    clean_postal_code(digits("1234567890", zero)), "1234567890"
                )

    def test_postal_code_ignores_spaces_and_hyphens(self):
        self.assertEqual(clean_postal_code(" 12345-67890 "), "1234567890")

    def test_postal_code_blank_stays_blank(self):
        self.assertEqual(clean_postal_code(""), "")
        self.assertEqual(clean_postal_code("  "), "")

    def test_postal_code_rejects_wrong_length(self):
        for bad in ("123456789", "12345678901"):
            with self.subTest(bad=bad):
                with self.assertRaises(serializers.ValidationError):
                    clean_postal_code(bad)

    def test_postal_code_rejects_letters(self):
        with self.assertRaises(serializers.ValidationError):
            clean_postal_code("12345abcde")


class StoreAddressApiTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)
        self.url = f"/api/v1/stores/{self.store.id}/"

    def _patch(self, data, client=None):
        return (client or self.client).patch(self.url, data, format="json")

    def _reload(self):
        self.store.refresh_from_db()
        return self.store

    def test_new_store_has_empty_address_fields(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        for name in ADDRESS_FIELDS:
            self.assertEqual(response.json()[name], "")

    def test_patch_sets_all_three_fields(self):
        response = self._patch(
            {"province": "تهران", "city": "شهریار", "postal_code": "1234567890"}
        )
        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["province"], "تهران")
        self.assertEqual(body["city"], "شهریار")
        self.assertEqual(body["postal_code"], "1234567890")
        store = self._reload()
        self.assertEqual(
            (store.province, store.city, store.postal_code),
            ("تهران", "شهریار", "1234567890"),
        )

    def test_patch_only_city_keeps_other_fields(self):
        services.update_store(
            actor=self.owner,
            store=self.store,
            province="تهران",
            city="شهریار",
            postal_code="1234567890",
        )
        response = self._patch({"city": "کرج"})
        self.assertEqual(response.status_code, 200)
        store = self._reload()
        self.assertEqual(store.city, "کرج")
        self.assertEqual(store.province, "تهران")
        self.assertEqual(store.postal_code, "1234567890")

    def test_patch_normalizes_arabic_letters(self):
        response = self._patch(
            {"province": ARABIC_KERMAN, "city": f"  {ARABIC_YAZD} "}
        )
        self.assertEqual(response.status_code, 200)
        store = self._reload()
        self.assertEqual(store.province, PERSIAN_KERMAN)
        self.assertEqual(store.city, PERSIAN_YAZD)

    def test_patch_converts_persian_digits_in_postal_code(self):
        for zero in (PERSIAN_ZERO, ARABIC_ZERO):
            with self.subTest(zero=zero):
                response = self._patch({"postal_code": digits("1234567890", zero)})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(self._reload().postal_code, "1234567890")

    def test_invalid_postal_code_is_rejected(self):
        for bad in ("123456789", "12345678901", "12345abcde"):
            with self.subTest(bad=bad):
                response = self._patch({"postal_code": bad})
                self.assertEqual(response.status_code, 400)
                self.assertEqual(self._reload().postal_code, "")

    def test_too_long_province_is_rejected(self):
        response = self._patch({"province": "ا" * 101})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._reload().province, "")

    def test_too_long_city_is_rejected(self):
        response = self._patch({"city": "ا" * 101})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self._reload().city, "")

    def test_blank_values_clear_the_fields(self):
        services.update_store(
            actor=self.owner,
            store=self.store,
            province="تهران",
            city="شهریار",
            postal_code="1234567890",
        )
        response = self._patch({"province": "", "city": "", "postal_code": ""})
        self.assertEqual(response.status_code, 200)
        store = self._reload()
        self.assertEqual((store.province, store.city, store.postal_code), ("", "", ""))

    def test_list_shows_address_fields(self):
        services.update_store(
            actor=self.owner, store=self.store, province="تهران", city="شهریار"
        )
        response = self.client.get("/api/v1/stores/")
        self.assertEqual(response.status_code, 200)
        item = next(row for row in response.json() if row["id"] == self.store.id)
        self.assertEqual(item["province"], "تهران")
        self.assertEqual(item["city"], "شهریار")
        self.assertEqual(item["postal_code"], "")

    def test_change_writes_one_log_without_values(self):
        self._patch({"city": "کرج"})
        logs = AuditLog.objects.filter(action=LOG_ACTION)
        self.assertEqual(logs.count(), 1)
        metadata = logs.get().metadata
        self.assertEqual(metadata["changed"], ["city"])
        self.assertNotIn("کرج", str(metadata))

    def test_same_values_write_no_log(self):
        response = self._patch({"city": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(AuditLog.objects.filter(action=LOG_ACTION).count(), 0)

    def test_member_with_view_only_can_read_but_not_change(self):
        member, _membership = add_member(self.store, ["store.profile.view"])
        member_client = APIClient()
        member_client.force_authenticate(user=member)
        self.assertEqual(member_client.get(self.url).status_code, 200)
        response = self._patch({"city": "کرج"}, client=member_client)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self._reload().city, "")

    def test_outsider_gets_404(self):
        stranger_client = APIClient()
        stranger_client.force_authenticate(user=make_user())
        response = self._patch({"city": "کرج"}, client=stranger_client)
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self._reload().city, "")


class StoreAddressCreateTests(TestCase):
    def setUp(self):
        self.owner, _store = make_store()
        self.client = APIClient()
        self.client.force_authenticate(user=self.owner)

    def test_service_create_saves_address_fields(self):
        created = services.create_store(
            user=self.owner,
            name="شعبه دو",
            phone_number="09121234567",
            province="تهران",
            city="شهریار",
            postal_code="1234567890",
        )
        store = Store.objects.get(pk=created.pk)
        self.assertEqual(
            (store.province, store.city, store.postal_code),
            ("تهران", "شهریار", "1234567890"),
        )

    def test_service_create_defaults_to_empty(self):
        created = services.create_store(
            user=self.owner, name="شعبه دو", phone_number="09121234567"
        )
        store = Store.objects.get(pk=created.pk)
        self.assertEqual((store.province, store.city, store.postal_code), ("", "", ""))

    def test_post_creates_store_with_address_fields(self):
        response = self.client.post(
            "/api/v1/stores/",
            {
                "name": "شعبه سه",
                "phone_number": "09121234567",
                "province": ARABIC_KERMAN,
                "city": "  شهریار ",
                "postal_code": digits("1234567890", PERSIAN_ZERO),
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["province"], PERSIAN_KERMAN)
        self.assertEqual(body["city"], "شهریار")
        self.assertEqual(body["postal_code"], "1234567890")

    def test_post_with_invalid_postal_code_creates_nothing(self):
        before = Store.objects.count()
        response = self.client.post(
            "/api/v1/stores/",
            {"name": "شعبه چهار", "phone_number": "09121234567", "postal_code": "123"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(Store.objects.count(), before)


class StoreAddressExposureTests(TestCase):
    def setUp(self):
        _owner, self.store = make_store()
        self.store.province = "تهران"
        self.store.city = "شهریار"
        self.store.postal_code = "1234567890"
        self.store.save()

    def test_public_serializer_hides_address_fields(self):
        data = PublicStoreSerializer(self.store).data
        self.assertFalse(ADDRESS_FIELDS & set(data))
        self.assertNotIn("address", data)

    def test_admin_detail_shows_them_but_admin_list_does_not(self):
        detail = AdminStoreDetailSerializer(self.store).data
        listing = AdminStoreListSerializer(self.store).data
        self.assertTrue(ADDRESS_FIELDS <= set(detail))
        self.assertFalse(ADDRESS_FIELDS & set(listing))