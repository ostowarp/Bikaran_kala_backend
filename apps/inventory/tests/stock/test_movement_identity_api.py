"""Who a seller sees as the actor of a movement."""
from apps.access.factories import add_member, add_platform_member, make_user
from apps.inventory.stock import selectors
from apps.inventory.stock.serializers import SellerStockMovementSerializer
from apps.inventory.tests.warehouses.base import make_warehouse

from .api_base import SellerStockTestBase
from .base import make_movement, make_stock_item

STOCK_VIEW = "inventory.stock.view"
PLATFORM_VIEW = "platform.inventory.stock.view"


class MovementIdentityTests(SellerStockTestBase):
    def setUp(self):
        super().setUp()
        self.item = make_stock_item(self.wh, self.variant, self.store, 5)

    def move(self, actor, kind="count_in", change="2", item=None):
        return make_movement(
            item or self.item, change=change, kind=kind, actor=actor
        )

    def rows(self):
        url = f"/api/v1/stores/{self.store.pk}/stock-movements/"
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return {row["id"]: row for row in response.data["results"]}

    def test_active_member_is_shown(self):
        member, _ = add_member(self.store, [STOCK_VIEW])
        movement = self.move(member)
        self.assertEqual(self.rows()[movement.pk]["actor_id"], member.pk)

    def test_platform_staff_is_hidden_for_every_kind(self):
        staff, _ = add_platform_member([PLATFORM_VIEW])
        movements = [
            self.move(staff, kind="count_in", change="2"),
            self.move(staff, kind="count_out", change="-2"),
            self.move(staff, kind="adjustment", change="1"),
        ]
        rows = self.rows()
        for movement in movements:
            self.assertEqual(movement.actor_id, staff.pk)
            self.assertIsNone(rows[movement.pk]["actor_id"])

    def test_former_member_is_hidden(self):
        member, membership = add_member(self.store, [STOCK_VIEW])
        movement = self.move(member)
        membership.is_active = False
        membership.save()
        self.assertIsNone(self.rows()[movement.pk]["actor_id"])

    def test_central_warehouse_hides_even_a_member(self):
        central = make_warehouse(None, "Central")
        item = make_stock_item(central, self.variant, self.store, 5)
        movement = self.move(self.owner, item=item)
        self.assertIsNone(self.rows()[movement.pk]["actor_id"])

    def test_platform_adjustment_hides_even_a_member(self):
        movement = self.move(
            self.owner, kind="platform_adjustment", change="1"
        )
        row = self.rows()[movement.pk]
        self.assertIsNone(row["actor_id"])
        self.assertTrue(row["is_platform"])

    def test_serializer_without_context_hides_everyone(self):
        movement = self.move(self.owner)
        data = SellerStockMovementSerializer(movement).data
        self.assertIsNone(data["actor_id"])

    def test_adjust_response_shows_the_seller_own_actor(self):
        response = self.client.post(
            f"/api/v1/stores/{self.store.pk}/stock/adjust/",
            {
                "warehouse_id": self.wh.pk,
                "variant_id": self.variant.pk,
                "change": "3",
                "reason": "ثبت اولیه کالا",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.data["actor_id"], self.owner.pk)

    def test_member_ids_selector(self):
        active, _ = add_member(self.store, [STOCK_VIEW])
        former, membership = add_member(self.store, [STOCK_VIEW])
        membership.is_active = False
        membership.save()
        stranger = make_user()
        ids = selectors.get_store_member_user_ids(self.store)
        self.assertEqual(ids, {self.owner.pk, active.pk})
        self.assertNotIn(former.pk, ids)
        self.assertNotIn(stranger.pk, ids)