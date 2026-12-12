"""API tests of GET/PUT /api/v1/platform/invoice-print-settings/."""
from apps.core.models import AuditLog
from apps.invoices import rules
from apps.invoices.models import PlatformProfile
from apps.invoices.platform import services
from apps.invoices.tests.api_base import PlatformApiBase, client_for

URL = "/api/v1/platform/invoice-print-settings/"
BODY = {"invoice": {"title": "T", "show_tax": False}}
INVALID = {
    "empty title": {"title": ""},
    "long title": {"title": "x" * (rules.TITLE_MAX_LENGTH + 1)},
    "long footer": {"footer_text": "x" * (rules.FOOTER_MAX_LENGTH + 1)},
    "paper size": {"paper_size": "a3"},
    "color": {"line_color": "red"},
    "no copies": {"copies": []},
    "repeated copy": {"copies": ["buyer", "buyer"]},
    "unknown copy": {"copies": ["boss"]},
    "not a bool": {"show_tax": "maybe"},
}


def defaults():
    return rules.default_platform_config()


class PrintGetTests(PlatformApiBase):
    url = URL

    def test_anonymous_gets_401(self):
        self.assertEqual(self.get().status_code, 401)

    def test_users_without_permission_get_403(self):
        for user in self.no_access_users():
            with self.subTest(user=user.pk):
                self.assertEqual(self.get(user).status_code, 403)

    def test_without_row_returns_defaults_and_creates_nothing(self):
        response = self.get(self.viewer)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, defaults())
        self.assertEqual(PlatformProfile.objects.count(), 0)

    def test_with_row_fills_the_missing_keys(self):
        PlatformProfile.objects.create(
            name="A", print_config={"invoice": {"title": "T"}}
        )
        response = self.get(self.viewer)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["invoice"]["title"], "T")
        self.assertTrue(response.data["invoice"]["show_tax"])
        self.assertEqual(response.data["invoice"]["copies"], ["buyer"])


class PrintPutTests(PlatformApiBase):
    url = URL

    def rows(self):
        return PlatformProfile.objects.count()

    def test_anonymous_gets_401(self):
        self.assertEqual(self.put(None, BODY).status_code, 401)
        self.assertEqual(self.rows(), 0)

    def test_users_without_permission_get_403(self):
        for user in self.no_access_users():
            with self.subTest(user=user.pk):
                self.assertEqual(self.put(user, BODY).status_code, 403)
        self.assertEqual(self.rows(), 0)

    def test_viewer_cannot_update(self):
        self.assertEqual(self.put(self.viewer, BODY).status_code, 403)
        self.assertEqual(self.rows(), 0)

    def test_permission_is_checked_before_the_body(self):
        response = self.put(self.viewer, {"foo": 1})
        self.assertEqual(response.status_code, 403)

    def test_editor_saves_and_gets_the_complete_config(self):
        response = self.put(self.editor, BODY)
        self.assertEqual(response.status_code, 200)
        invoice = response.data["invoice"]
        default = defaults()["invoice"]
        self.assertEqual(set(invoice), set(default))
        self.assertEqual(invoice["title"], "T")
        self.assertFalse(invoice["show_tax"])
        self.assertEqual(invoice["paper_size"], default["paper_size"])
        row = PlatformProfile.objects.get()
        self.assertEqual(row.print_config, response.data)

    def test_get_returns_what_was_saved(self):
        self.put(self.editor, BODY)
        response = self.get(self.viewer)
        self.assertEqual(response.data["invoice"]["title"], "T")
        self.assertFalse(response.data["invoice"]["show_tax"])

    def test_second_put_replaces_everything(self):
        self.put(self.editor, BODY)
        response = self.put(self.editor, {"invoice": {"show_logo": False}})
        invoice = response.data["invoice"]
        default = defaults()["invoice"]
        self.assertEqual(invoice["title"], default["title"])
        self.assertTrue(invoice["show_tax"])
        self.assertFalse(invoice["show_logo"])
        self.assertEqual(self.rows(), 1)

    def test_empty_body_gives_the_defaults(self):
        response = self.put(self.editor, {})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, defaults())

    def test_without_row_creates_one_with_an_empty_name(self):
        self.put(self.editor, BODY)
        row = PlatformProfile.objects.get()
        self.assertEqual(row.pk, 1)
        self.assertEqual(row.name, "")

    def test_identity_is_not_touched(self):
        PlatformProfile.objects.create(name="Acme", phone="021")
        self.put(self.editor, BODY)
        row = PlatformProfile.objects.get()
        self.assertEqual(row.name, "Acme")
        self.assertEqual(row.phone, "021")

    def test_unknown_key_inside_invoice_gets_400(self):
        for key in ("show_stamp", "show_store_name", "show_seller_name"):
            with self.subTest(key=key):
                response = self.put(self.editor, {"invoice": {key: True}})
                self.assertEqual(response.status_code, 400)
                self.assertIn(key, str(response.data))
        self.assertEqual(self.rows(), 0)

    def test_unknown_top_level_key_gets_400(self):
        response = self.put(self.editor, {"receipt": {}})
        self.assertEqual(response.status_code, 400)
        self.assertIn("receipt", str(response.data))
        self.assertEqual(self.rows(), 0)

    def test_invalid_values_get_400(self):
        for name, section in INVALID.items():
            with self.subTest(case=name):
                response = self.put(self.editor, {"invoice": section})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), 0)

    def test_values_at_the_limit_are_accepted(self):
        section = {
            "title": "x" * rules.TITLE_MAX_LENGTH,
            "footer_text": "x" * rules.FOOTER_MAX_LENGTH,
            "paper_size": "a5",
            "line_color": "#1A2B3C",
            "copies": ["platform", "seller", "buyer"],
        }
        response = self.put(self.editor, {"invoice": section})
        self.assertEqual(response.status_code, 200)
        for key, value in section.items():
            self.assertEqual(response.data["invoice"][key], value)

    def test_invoice_that_is_not_an_object_gets_400(self):
        response = self.put(self.editor, {"invoice": "title"})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), 0)

    def test_body_that_is_not_an_object_gets_400(self):
        response = self.put(self.editor, ["invoice"])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), 0)

    def test_other_methods_get_405(self):
        client = client_for(self.editor)
        for method in (client.patch, client.delete, client.post):
            with self.subTest(method=method.__name__):
                self.assertEqual(method(URL).status_code, 405)

    def test_multipart_gets_415(self):
        client = client_for(self.editor)
        response = client.put(URL, {"invoice": "x"}, format="multipart")
        self.assertEqual(response.status_code, 415)
        self.assertEqual(self.rows(), 0)

    def test_success_writes_one_log_without_store(self):
        self.put(self.editor, BODY)
        logs = AuditLog.objects.filter(
            action=services.PRINT_SETTINGS_UPDATED
        )
        self.assertEqual(logs.count(), 1)
        log = logs.get()
        self.assertEqual(log.actor, self.editor)
        self.assertIsNone(log.store_id)

    def test_failed_update_writes_no_log(self):
        self.put(self.editor, {"invoice": {"title": ""}})
        self.put(self.viewer, BODY)
        logs = AuditLog.objects.filter(
            action=services.PRINT_SETTINGS_UPDATED
        )
        self.assertFalse(logs.exists())