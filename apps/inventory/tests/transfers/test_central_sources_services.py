"""Goods leaving the central warehouse have no places."""
from rest_framework.exceptions import ValidationError

from apps.inventory.models import StockMovement
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.transfers.base import STATUS
from apps.inventory.tests.transfers.test_ship_receive_services import (
    FlowBase, R2S,
)
from apps.inventory.transfers import rules, services


class CentralSourceTests(FlowBase):
    def test_ship_from_central_records_no_sources(self):
        self.stock(self.central, "10")
        transfer = self.approved(R2S)
        self.ship(transfer)
        moves = StockMovement.objects.filter(
            reference_type=services.REFERENCE_TYPE,
            reference_id=str(transfer.pk),
            stock_item__warehouse=self.central,
        )
        (out,) = moves
        self.assertEqual(out.placement_sources, {})

    def test_ship_with_place_says_central_has_none(self):
        self.stock(self.central, "10")
        place = make_location(self.wh, "A-1")
        transfer = self.approved(R2S)
        with self.assertRaises(ValidationError) as caught:
            services.ship_transfer(
                actor=self.admin, transfer=transfer, side=rules.PLATFORM,
                locations={self.variant.pk: place.pk},
            )
        self.assertIn("مرکزی", str(caught.exception.detail["lines"]))
        self.assertEqual(self.reload(transfer).status, STATUS.APPROVED)