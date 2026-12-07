"""Seller apply needs the stock adjust permission as well as manage."""

from rest_framework.test import APIClient

from apps.access.factories import add_member, make_store
from apps.inventory.tests.stocktakes.test_stocktake_status_api import (
    MANAGE,
    VIEW,
    StatusApiBase,
    action_url,
)
from apps.inventory.tests.warehouses.api_base import client_for

ADJUST = "inventory.stock.adjust"
UNKNOWN_BODY = {"unknown": 1}


class ApplyPermissionBase(StatusApiBase):
    def member_client(self, *codes):
        user, _ = add_member(self.store, list(codes))
        return client_for(user)

    def missing_id(self):
        return self.stocktake.pk + 9999


class ApplyPermissionTests(ApplyPermissionBase):
    def test_member_with_only_manage_cannot_apply(self):
        self.submitted(differences=True)
        client = self.member_client(MANAGE)
        response = self.post("apply", client=client)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.status_now(), "submitted")
        self.assert_stock_untouched()

    def test_member_with_manage_and_adjust_can_apply(self):
        self.submitted(differences=True)
        client = self.member_client(MANAGE, ADJUST)
        response = self.post("apply", client=client)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_now(), "applied")

    def test_owner_can_apply(self):
        self.submitted(differences=True)
        response = self.post("apply")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_now(), "applied")

    def test_member_with_only_adjust_cannot_apply(self):
        self.submitted(differences=True)
        response = self.post("apply", client=self.member_client(ADJUST))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.status_now(), "submitted")
        self.assert_stock_untouched()

    def test_member_with_only_view_cannot_apply(self):
        self.submitted(differences=True)
        response = self.post("apply", client=self.member_client(VIEW))
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.status_now(), "submitted")


class ApplyPermissionOrderTests(ApplyPermissionBase):
    def test_missing_id_with_only_manage_is_403(self):
        client = self.member_client(MANAGE)
        response = self.post(
            "apply", client=client, stocktake_id=self.missing_id()
        )
        self.assertEqual(response.status_code, 403)

    def test_bad_body_with_only_manage_is_403(self):
        self.submitted()
        client = self.member_client(MANAGE)
        response = self.post("apply", UNKNOWN_BODY, client=client)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.status_now(), "submitted")

    def test_missing_id_with_both_permissions_is_404(self):
        client = self.member_client(MANAGE, ADJUST)
        response = self.post(
            "apply", client=client, stocktake_id=self.missing_id()
        )
        self.assertEqual(response.status_code, 404)

    def test_bad_body_with_both_permissions_is_400(self):
        self.submitted()
        client = self.member_client(MANAGE, ADJUST)
        response = self.post("apply", UNKNOWN_BODY, client=client)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.status_now(), "submitted")

    def test_adjust_only_with_missing_id_is_403(self):
        client = self.member_client(ADJUST)
        response = self.post(
            "apply", client=client, stocktake_id=self.missing_id()
        )
        self.assertEqual(response.status_code, 403)


class OtherActionsNeedOnlyManageTests(ApplyPermissionBase):
    def test_submit_works_with_only_manage(self):
        self.count_matching()
        response = self.post("submit", client=self.member_client(MANAGE))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_now(), "submitted")

    def test_cancel_works_with_only_manage(self):
        response = self.post("cancel", client=self.member_client(MANAGE))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_now(), "cancelled")

    def test_reject_works_with_only_manage(self):
        self.submitted()
        response = self.post("reject", client=self.member_client(MANAGE))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_now(), "rejected")


class ApplyPermissionSecurityTests(ApplyPermissionBase):
    def test_stranger_gets_404(self):
        self.submitted()
        stranger, _ = make_store()
        response = self.post("apply", client=client_for(stranger))
        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.status_now(), "submitted")

    def test_anonymous_cannot_apply(self):
        self.submitted()
        url = action_url(self.store.pk, self.stocktake.pk, "apply")
        response = APIClient().post(url, {}, format="json")
        self.assertIn(response.status_code, (401, 403))
        self.assertEqual(self.status_now(), "submitted")