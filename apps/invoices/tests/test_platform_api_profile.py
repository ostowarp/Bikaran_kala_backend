"""API tests of GET/PUT /api/v1/platform/invoice-profile/."""
from apps.core.models import AuditLog
from apps.invoices import rules
from apps.invoices.models import PlatformProfile
from apps.invoices.platform import services
from apps.invoices.tests.api_base import PlatformApiBase, client_for

URL = "/api/v1/platform/invoice-profile/"
FIELDS = {"name", "address", "phone", "postal_code", "economic_code"}
FULL = {
    "name": "  Acme  ",
    "address": "Addr",
    "phone": "021",
    "postal_code": "1234567890",
    "economic_code": "E1",
}
LIMITS = {
    "name": rules.MAX_NAME_LENGTH,
    "address": rules.MAX_ADDRESS_LENGTH,
    "phone": rules.MAX_PHONE_LENGTH,
    "postal_code": rules.MAX_POSTAL_CODE_LENGTH,
    "economic_code": rules.MAX_ECONOMIC_CODE_LENGTH,
}


class ProfileGetTests(PlatformApiBase):
    url = URL

    def test_anonymous_gets_401(self):
        self.assertEqual(self.get().status_code, 401)

    def test_users_without_permission_get_403(self):
        for user in self.no_access_users():
            with self.subTest(user=user.pk):
                self.assertEqual(self.get(user).status_code, 403)

    def test_without_row_returns_empty_fields_and_creates_nothing(self):
        response = self.get(self.viewer)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(set(response.data.values()), {""})
        self.assertEqual(PlatformProfile.objects.count(), 0)

    def test_with_row_returns_saved_values_without_logo(self):
        PlatformProfile.objects.create(name="Acme", phone="021")
        response = self.get(self.viewer)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["name"], "Acme")
        self.assertEqual(response.data["phone"], "021")


class ProfilePutTests(PlatformApiBase):
    url = URL

    def rows(self):
        return PlatformProfile.objects.count()

    def test_anonymous_gets_401(self):
        self.assertEqual(self.put(None, FULL).status_code, 401)
        self.assertEqual(self.rows(), 0)

    def test_users_without_permission_get_403(self):
        for user in self.no_access_users():
            with self.subTest(user=user.pk):
                self.assertEqual(self.put(user, FULL).status_code, 403)
        self.assertEqual(self.rows(), 0)

    def test_viewer_cannot_update(self):
        self.assertEqual(self.put(self.viewer, FULL).status_code, 403)
        self.assertEqual(self.rows(), 0)

    def test_permission_is_checked_before_the_body(self):
        response = self.put(self.viewer, {"foo": 1})
        self.assertEqual(response.status_code, 403)

    def test_editor_saves_and_gets_trimmed_values(self):
        response = self.put(self.editor, FULL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(response.data["name"], "Acme")
        row = PlatformProfile.objects.get()
        self.assertEqual(row.pk, 1)
        self.assertEqual(row.name, "Acme")
        self.assertEqual(row.postal_code, "1234567890")

    def test_get_returns_what_was_saved(self):
        self.put(self.editor, FULL)
        response = self.get(self.viewer)
        self.assertEqual(response.data["name"], "Acme")
        self.assertEqual(response.data["economic_code"], "E1")

    def test_second_put_replaces_everything(self):
        self.put(self.editor, FULL)
        response = self.put(self.editor, {"name": "B"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["name"], "B")
        self.assertEqual(response.data["address"], "")
        row = PlatformProfile.objects.get()
        self.assertEqual(row.phone, "")
        self.assertEqual(row.economic_code, "")
        self.assertEqual(self.rows(), 1)

    def test_print_config_is_not_touched(self):
        config = {"invoice": {"title": "T"}}
        PlatformProfile.objects.create(name="A", print_config=config)
        self.put(self.editor, FULL)
        self.assertEqual(PlatformProfile.objects.get().print_config, config)

    def test_values_at_the_limit_are_accepted(self):
        body = {key: "1" * limit for key, limit in LIMITS.items()}
        response = self.put(self.editor, body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, body)

    def test_values_over_the_limit_get_400(self):
        for key, limit in LIMITS.items():
            with self.subTest(key=key):
                body = dict(FULL, **{key: "1" * (limit + 1)})
                response = self.put(self.editor, body)
                self.assertEqual(response.status_code, 400)
                self.assertIn(key, str(response.data))
        self.assertEqual(self.rows(), 0)

    def test_missing_name_gets_400(self):
        body = {"address": "Addr"}
        response = self.put(self.editor, body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", str(response.data))
        self.assertEqual(self.rows(), 0)

    def test_blank_name_gets_400(self):
        response = self.put(self.editor, {"name": "   "})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), 0)

    def test_unknown_field_gets_400(self):
        response = self.put(self.editor, dict(FULL, foo="x"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("foo", str(response.data))
        self.assertEqual(self.rows(), 0)

    def test_body_that_is_not_an_object_gets_400(self):
        response = self.put(self.editor, ["name"])
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.rows(), 0)

    def test_other_methods_get_405(self):
        client = client_for(self.editor)
        for method in (client.patch, client.delete, client.post):
            with self.subTest(method=method.__name__):
                self.assertEqual(method(URL).status_code, 405)

    def test_multipart_gets_415(self):
        client = client_for(self.editor)
        response = client.put(URL, FULL, format="multipart")
        self.assertEqual(response.status_code, 415)
        self.assertEqual(self.rows(), 0)

    def test_success_writes_one_log_without_store(self):
        self.put(self.editor, FULL)
        logs = AuditLog.objects.filter(action=services.PROFILE_UPDATED)
        self.assertEqual(logs.count(), 1)
        log = logs.get()
        self.assertEqual(log.actor, self.editor)
        self.assertIsNone(log.store_id)

    def test_failed_update_writes_no_log(self):
        self.put(self.editor, {"name": "   "})
        self.put(self.viewer, FULL)
        logs = AuditLog.objects.filter(action=services.PROFILE_UPDATED)
        self.assertFalse(logs.exists())