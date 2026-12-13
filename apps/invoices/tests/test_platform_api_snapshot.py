"""Issued online invoices keep their own copy of the platform identity."""
from apps.invoices.tests.api_base import UPDATE, VIEW, client_for, make_staff
from apps.invoices.tests.test_services_online import OnlineBase

PROFILE_URL = "/api/v1/platform/invoice-profile/"
PRINT_URL = "/api/v1/platform/invoice-print-settings/"
FIELDS = (
    "issuer_name",
    "issuer_address",
    "issuer_phone",
    "issuer_postal_code",
)


class PlatformSnapshotTests(OnlineBase):
    def setUp(self):
        super().setUp()
        self.editor = make_staff([VIEW, UPDATE])
        self.client = client_for(self.editor)
        self.invoice = self.issue_online()
        self.before = {f: getattr(self.invoice, f) for f in FIELDS}

    def saved(self):
        self.invoice.refresh_from_db()
        return {f: getattr(self.invoice, f) for f in FIELDS}

    def test_profile_change_does_not_change_an_old_invoice(self):
        body = {"name": "New name", "address": "New address"}
        response = self.client.put(PROFILE_URL, body, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.saved(), self.before)
        self.assertEqual(self.before["issuer_name"], "Bikaran")

    def test_print_change_does_not_change_an_old_invoice(self):
        body = {"invoice": {"title": "Other", "show_tax": False}}
        response = self.client.put(PRINT_URL, body, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.saved(), self.before)

    def test_next_invoice_uses_the_new_identity(self):
        body = {"name": "New name", "phone": "021"}
        self.client.put(PROFILE_URL, body, format="json")
        newer = self.issue_online()
        self.assertEqual(newer.issuer_name, "New name")
        self.assertEqual(newer.issuer_phone, "021")
        self.assertEqual(newer.issuer_address, "")