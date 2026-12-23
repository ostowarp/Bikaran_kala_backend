"""Payment gateways of the online checkout.

Only the mock gateway exists. It uses no network, so it may run inside
the transaction of the order. A real gateway sends the buyer away and
comes back later; it needs its own plan and must stay outside the
transaction.
"""
from django.conf import settings

from .errors import PaymentUnavailable

MOCK = "mock"


class MockGateway:
    """Takes every payment at once and returns a reference."""

    name = MOCK

    def charge(self, amount, reference):
        """Pretend to take amount rials; return the payment reference."""
        return f"mock-{reference}"

    def refund(self, amount, reference):
        """Pretend to give amount rials back; return a reference."""
        return f"mock-refund-{reference}"


def get_gateway():
    """The gateway the settings switch on; 503 when there is none."""
    if getattr(settings, "ONLINE_PAYMENT_GATEWAY", "") == MOCK:
        return MockGateway()
    raise PaymentUnavailable()