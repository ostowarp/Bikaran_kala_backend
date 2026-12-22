"""Cancel: no transaction is open while Tipax is called."""
from django.db import connection

from .test_shipment_cancel import OK, CancelTestBase


class CancelTransactionTests(CancelTestBase):
    def test_no_transaction_during_the_calls(self):
        self.registered()
        baseline = len(connection.savepoint_ids)
        self.run_cancel(OK)
        self.assertEqual(self.transport.depths, [baseline, baseline])
# END_OF_FILE