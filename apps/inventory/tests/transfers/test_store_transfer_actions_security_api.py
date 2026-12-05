"""Security tests of the seller transfer workflow actions."""

from apps.access.factories import add_member, make_store
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED
from apps.inventory.tests.stock.base import (
    make_stock_variant,
    make_store_product,
)
from apps.inventory.tests.transfers.test_ship_receive_services import S2P
from apps.inventory.tests.transfers.test_store_transfer_actions_api import (
    ActionBase,
    action_url,
)
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse
from apps.inventory.transfers import services

ACTIONS = ("cancel", "ship", "receive")
VIEW = "inventory.transfer.view"
CREATE = "inventory.transfer.create"
APPROVE = "inventory.transfer.approve"


class ActionSecurityTests(ActionBase):
    def other_transfer(self):
        """A transfer that belongs to another store."""
        other_owner, other_store = make_store()
        variant = make_stock_variant()
        make_store_product(other_store, variant, other_owner)
        warehouse = make_warehouse(other_store, "Theirs")
        return services.request_transfer(
            actor=other_owner, kind=S2P,
            from_warehouse=warehouse, to_warehouse=self.central,
            owner=other_store,
            lines=[{"variant": variant, "quantity": "5"}],
        )

    def assert_untouched(self, transfer):
        self.assertEqual(self.reload(transfer).status, "requested")

    def test_stranger_gets_404(self):
        stranger, _ = make_store()
        transfer = self.requested()
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.act(
                    transfer, action, client=client_for(stranger)
                )
                self.assertEqual(response.status_code, 404)
        self.assert_untouched(transfer)

    def test_members_without_create_permission_get_403(self):
        transfer = self.requested()
        for code in (VIEW, APPROVE):
            user, _ = add_member(self.store, [code])
            for action in ACTIONS:
                with self.subTest(code=code, action=action):
                    response = self.act(
                        transfer, action, client=client_for(user)
                    )
                    self.assertEqual(response.status_code, 403)
        self.assert_untouched(transfer)

    def test_member_with_create_permission_can_cancel(self):
        user, _ = add_member(self.store, [CREATE])
        transfer = self.requested()
        response = self.act(transfer, "cancel", client=client_for(user))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["cancelled_by_id"], user.pk)

    def test_unauthenticated_user_is_rejected(self):
        transfer = self.requested()
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.act(transfer, action, client=client_for())
                self.assertIn(response.status_code, UNAUTHENTICATED)
        self.assert_untouched(transfer)

    def test_other_store_transfer_looks_like_a_missing_one(self):
        theirs = self.other_transfer()
        for action in ACTIONS:
            with self.subTest(action=action):
                other = self.act(theirs, action)
                missing = self.client.post(
                    action_url(self.store.pk, 999999, action),
                    {},
                    format="json",
                )
                self.assertEqual(other.status_code, 404)
                self.assertEqual(missing.status_code, 404)
                self.assertEqual(other.data, missing.data)
        self.assert_untouched(theirs)

    def test_wrong_methods_get_405(self):
        transfer = self.requested()
        for action in ACTIONS:
            url = action_url(self.store.pk, transfer.pk, action)
            for method in ("get", "put", "patch", "delete"):
                with self.subTest(action=action, method=method):
                    response = getattr(self.client, method)(url)
                    self.assertEqual(response.status_code, 405)
        self.assert_untouched(transfer)

    def test_multipart_gets_415(self):
        transfer = self.requested()
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.client.post(
                    action_url(self.store.pk, transfer.pk, action),
                    {},
                    format="multipart",
                )
                self.assertEqual(response.status_code, 415)
        self.assert_untouched(transfer)