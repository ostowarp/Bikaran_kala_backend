from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store
from apps.core.models import AuditLog
from apps.stores.models import StorePrintSettings
from apps.stores.print_settings import rules, services

PRINT = "sales.invoice.print"
VIEW = "store.settings.view"
UPDATE = "store.settings.update"


def saved_logs():
    return AuditLog.objects.filter(action=services.PRINT_SETTINGS_UPDATED)


class PrintSettingsApiBase(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.url = reverse("store-print-settings", args=[self.store.pk])
        self.client = APIClient()

    def login(self, user):
        self.client.force_authenticate(user=user)

    def put(self, body):
        return self.client.put(self.url, body, format="json")

    def details(self, response):
        return response.data["error"]["details"]


class PrintSettingsAccessTests(PrintSettingsApiBase):
    def test_anonymous_gets_401(self):
        self.assertEqual(self.client.get(self.url).status_code, 401)
        self.assertEqual(self.put({}).status_code, 401)

    def test_outsider_gets_404(self):
        other_owner, _ = make_store()
        self.login(other_owner)
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.put({}).status_code, 404)

    def test_unknown_store_gets_404(self):
        self.login(self.owner)
        url = reverse("store-print-settings", args=[999999])
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_member_without_permissions_gets_403(self):
        user, _ = add_member(self.store, [])
        self.login(user)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.put({}).status_code, 403)

    def test_print_permission_can_read_but_not_write(self):
        user, _ = add_member(self.store, [PRINT])
        self.login(user)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.put({}).status_code, 403)

    def test_view_permission_can_read_but_not_write(self):
        user, _ = add_member(self.store, [VIEW])
        self.login(user)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.put({}).status_code, 403)

    def test_update_permission_can_write(self):
        user, _ = add_member(self.store, [UPDATE])
        self.login(user)
        self.assertEqual(self.put({}).status_code, 200)

    def test_owner_can_read_and_write(self):
        self.login(self.owner)
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertEqual(self.put({}).status_code, 200)


class PrintSettingsReadTests(PrintSettingsApiBase):
    def test_get_without_row_returns_defaults(self):
        self.login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, rules.default_config())
        self.assertEqual(StorePrintSettings.objects.count(), 0)

    def test_get_fills_missing_keys_of_old_row(self):
        StorePrintSettings.objects.create(
            store=self.store, config={"invoice": {"title": "قدیمی"}}
        )
        self.login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.data["invoice"]["title"], "قدیمی")
        self.assertEqual(response.data["invoice"]["paper_size"], "a4")
        self.assertEqual(
            response.data["receipt"], rules.default_config()["receipt"]
        )

    def test_get_returns_saved_settings(self):
        services.update_print_settings(
            actor=self.owner,
            store=self.store,
            config={"receipt": {"paper_size": "58mm"}},
        )
        self.login(self.owner)
        response = self.client.get(self.url)
        self.assertEqual(response.data["receipt"]["paper_size"], "58mm")


class PrintSettingsWriteTests(PrintSettingsApiBase):
    def test_put_returns_full_config(self):
        self.login(self.owner)
        response = self.put({"invoice": {"title": "فاکتور من"}})
        defaults = rules.default_config()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["invoice"]["title"], "فاکتور من")
        self.assertEqual(
            set(response.data["invoice"]), set(defaults["invoice"])
        )
        self.assertEqual(response.data["receipt"], defaults["receipt"])

    def test_put_replaces_whole_config(self):
        self.login(self.owner)
        self.put({"invoice": {"title": "اول"}})
        response = self.put({"receipt": {"paper_size": "58mm"}})
        defaults = rules.default_config()
        self.assertEqual(
            response.data["invoice"]["title"], defaults["invoice"]["title"]
        )
        self.assertEqual(response.data["receipt"]["paper_size"], "58mm")

    def test_empty_body_resets_to_defaults(self):
        self.login(self.owner)
        self.put({"invoice": {"title": "اول"}})
        response = self.put({})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, rules.default_config())
        self.assertEqual(self.client.get(self.url).data, rules.default_config())

    def test_put_writes_one_log(self):
        self.login(self.owner)
        self.put({"invoice": {"title": "عنوان"}})
        entries = saved_logs()
        self.assertEqual(entries.count(), 1)
        self.assertEqual(entries.first().actor, self.owner)

    def test_only_json_is_accepted(self):
        self.login(self.owner)
        response = self.client.put(self.url, {"x": "1"}, format="multipart")
        self.assertEqual(response.status_code, 415)

    def test_patch_and_delete_are_not_allowed(self):
        self.login(self.owner)
        self.assertEqual(
            self.client.patch(self.url, {}, format="json").status_code, 405
        )
        self.assertEqual(self.client.delete(self.url).status_code, 405)


class PrintSettingsValidationTests(PrintSettingsApiBase):
    def test_unknown_top_level_key(self):
        self.login(self.owner)
        response = self.put({"other": {}})
        self.assertEqual(response.status_code, 400)
        self.assertIn("other", self.details(response))

    def test_unknown_key_inside_section(self):
        self.login(self.owner)
        response = self.put({"invoice": {"nope": 1}})
        self.assertEqual(response.status_code, 400)
        self.assertIn("nope", self.details(response)["invoice"])

    def test_receipt_line_color_is_rejected(self):
        self.login(self.owner)
        response = self.put({"receipt": {"line_color": "#000000"}})
        self.assertEqual(response.status_code, 400)
        self.assertIn("line_color", self.details(response)["receipt"])

    def test_bad_values_are_rejected(self):
        self.login(self.owner)
        cases = [
            {"invoice": {"paper_size": "80mm"}},
            {"invoice": {"line_color": "red"}},
            {"invoice": {"copies": ["buyer", "buyer"]}},
            {"receipt": {"title": ""}},
            {"receipt": {"show_logo": "maybe"}},
            {"invoice": []},
        ]
        for body in cases:
            with self.subTest(body=body):
                self.assertEqual(self.put(body).status_code, 400)

    def test_error_has_custom_shape(self):
        self.login(self.owner)
        response = self.put({"other": {}})
        self.assertEqual(response.data["error"]["code"], "validation_error")

    def test_failed_put_changes_nothing(self):
        self.login(self.owner)
        self.put({"invoice": {"title": "اول"}})
        bad = self.put({"invoice": {"line_color": "red"}})
        self.assertEqual(bad.status_code, 400)
        after = self.client.get(self.url)
        self.assertEqual(after.data["invoice"]["title"], "اول")
        self.assertEqual(saved_logs().count(), 1)