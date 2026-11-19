from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.access.factories import make_store, make_store_role
from apps.core.models import AuditLog
from apps.invitations.services import create_invitation


class ViewActorTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()
        self.role = make_store_role(self.store, {"products.product.view"})
        self.api = APIClient()
        self.api.force_authenticate(self.owner)

    def test_cancel_invitation_api_logs_actor(self):
        invitation, _ = create_invitation(
            store=self.store,
            role=self.role,
            phone_number="09351234567",
            invited_by=self.owner,
        )
        url = reverse(
            "store-invitation-cancel",
            kwargs={"store_id": self.store.pk, "invitation_id": invitation.pk},
        )
        response = self.api.post(url)
        self.assertEqual(response.status_code, 200)
        log = AuditLog.objects.get(action="invitation.cancelled")
        self.assertEqual(log.actor, self.owner)

    def test_delete_role_api_logs_actor(self):
        url = f"/api/v1/stores/{self.store.pk}/roles/{self.role.pk}/"
        response = self.api.delete(url)
        self.assertEqual(response.status_code, 204)
        log = AuditLog.objects.get(action="role.deleted")
        self.assertEqual(log.actor, self.owner)