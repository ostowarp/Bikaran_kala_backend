"""Tipax client: cancel answers outside the 2xx range. No network."""
from apps.pricing.shipping.tipax.errors import TipaxRequestRejectedError

from .base import ClientTestBase, body, login_ok


class CancelStatusRangeTests(ClientTestBase):
    def test_a_status_outside_2xx_is_rejected(self):
        statuses = (199, 300, 301, 302, 304, 399, 400, 403)
        steps = [(status, body(["x"])) for status in statuses]
        client = self.make(login_ok(), *steps)
        for status in statuses:
            with self.subTest(status=status):
                with self.assertRaises(TipaxRequestRejectedError) as ctx:
                    client.cancel_parcel("T1")
                self.assertEqual(ctx.exception.upstream_status, status)
        self.assertEqual(len(self.transport.calls), 1 + len(statuses))

    def test_the_edges_of_2xx_are_accepted(self):
        client = self.make(login_ok(), (200, b"a"), (299, b"b"))
        self.assertEqual(client.cancel_parcel("T1"), b"a")
        self.assertEqual(client.cancel_parcel("T1"), b"b")
# END_OF_FILE