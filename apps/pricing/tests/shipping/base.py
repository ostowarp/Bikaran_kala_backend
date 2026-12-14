"""Shared helpers for the shipping rate tests."""

from apps.access.factories import make_user
from apps.pricing.models import ShippingRate

# Persian names written as escapes, so no look-alike letter slips in.
TEHRAN = "\u062a\u0647\u0631\u0627\u0646"
KARAJ = "\u06a9\u0631\u062c"
ALBORZ = "\u0627\u0644\u0628\u0631\u0632"
FARS = "\u0641\u0627\u0631\u0633"
SHIRAZ = "\u0634\u06cc\u0631\u0627\u0632"
# The same word as SHIRAZ, but with the Arabic yeh (U+064A).
SHIRAZ_ARABIC = "\u0634\u064a\u0631\u0627\u0632"


def make_rate(
    amount=100000,
    *,
    origin_province="",
    origin_city="",
    destination_province="",
    destination_city="",
    is_active=True,
    created_by=None,
):
    return ShippingRate.objects.create(
        created_by=created_by or make_user(),
        amount_rial=amount,
        origin_province=origin_province,
        origin_city=origin_city,
        destination_province=destination_province,
        destination_city=destination_city,
        is_active=is_active,
    )