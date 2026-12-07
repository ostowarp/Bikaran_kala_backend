"""Seller stocktake documents show only the store's own people."""

from apps.access.factories import add_member
from apps.inventory.stocktakes import selectors, services
from apps.inventory.stocktakes.serializers import (
    SellerStocktakeDetailSerializer,
)
from apps.inventory.tests.stocktakes.flow_base import StocktakeFlowBase

VIEW = "inventory.stocktake.view"
ACTOR_FIELDS = (
    "created_by_id",
    "submitted_by_id",
    "applied_by_id",
    "rejected_by_id",
    "cancelled_by_id",
)


class StocktakeIdentityApiTests(StocktakeFlowBase):
    def setUp(self):
        super().setUp()
        self.stock(self.wh, "10")

    def start_as(self, actor):
        return services.start_stocktake(
            actor=actor, warehouse=self.wh, kind="full"
        )

    def views(self, stocktake):
        """The list row and the details, as the store owner sees them."""
        base = f"/api/v1/stores/{self.store.pk}/stocktakes/"
        rows = self.client.get(base).data["results"]
        row = next(r for r in rows if r["id"] == stocktake.pk)
        detail = self.client.get(f"{base}{stocktake.pk}/").data
        return row, detail

    def assert_actor(self, stocktake, field, expected):
        for data in self.views(stocktake):
            self.assertEqual(data[field], expected)

    def test_platform_staff_creator_is_hidden(self):
        stocktake = self.start_as(self.admin)
        self.assertEqual(stocktake.created_by_id, self.admin.pk)
        self.assert_actor(stocktake, "created_by_id", None)

    def test_owner_creator_is_shown(self):
        stocktake = self.start_as(self.owner)
        self.assert_actor(stocktake, "created_by_id", self.owner.pk)

    def test_active_member_creator_is_shown(self):
        sara, _ = add_member(self.store, [VIEW])
        stocktake = self.start_as(sara)
        self.assert_actor(stocktake, "created_by_id", sara.pk)

    def test_former_member_creator_is_hidden(self):
        sara, membership = add_member(self.store, [VIEW])
        stocktake = self.start_as(sara)
        membership.is_active = False
        membership.save()
        self.assertEqual(stocktake.created_by_id, sara.pk)
        self.assert_actor(stocktake, "created_by_id", None)

    def test_details_without_member_ids_hide_everyone(self):
        stocktake = self.start_as(self.owner)
        self.assertEqual(stocktake.created_by_id, self.owner.pk)
        context = {"counts": selectors.get_stocktake_counts(stocktake)}
        data = SellerStocktakeDetailSerializer(
            stocktake, context=context
        ).data
        for field in ACTOR_FIELDS:
            self.assertIsNone(data[field])

    def test_member_creates_and_platform_staff_applies(self):
        sara, _ = add_member(self.store, [VIEW])
        stocktake = self.start_as(sara)
        self.count(stocktake, (self.line(stocktake), "10"))
        services.submit_stocktake(actor=sara, stocktake=stocktake)
        services.apply_stocktake(actor=self.admin, stocktake=stocktake)
        self.assertEqual(self.reload(stocktake).status, "applied")
        self.assert_actor(stocktake, "created_by_id", sara.pk)
        self.assert_actor(stocktake, "submitted_by_id", sara.pk)
        self.assert_actor(stocktake, "applied_by_id", None)

    def test_platform_staff_rejector_is_hidden(self):
        stocktake = self.start_as(self.owner)
        self.count(stocktake, (self.line(stocktake), "10"))
        services.submit_stocktake(actor=self.owner, stocktake=stocktake)
        services.reject_stocktake(
            actor=self.admin, stocktake=stocktake, reason="Count again"
        )
        saved = self.reload(stocktake)
        self.assertEqual(saved.rejected_by_id, self.admin.pk)
        self.assert_actor(stocktake, "rejected_by_id", None)

    def test_platform_staff_canceller_is_hidden(self):
        stocktake = self.start_as(self.owner)
        services.cancel_stocktake(actor=self.admin, stocktake=stocktake)
        saved = self.reload(stocktake)
        self.assertEqual(saved.cancelled_by_id, self.admin.pk)
        self.assert_actor(stocktake, "cancelled_by_id", None)