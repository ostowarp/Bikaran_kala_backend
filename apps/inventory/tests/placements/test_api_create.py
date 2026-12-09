from decimal import Decimal

from apps.access.factories import add_member, make_store
from apps.core.models import AuditLog
from apps.inventory.models import WarehouseLocation
from apps.inventory.tests.locations.base import make_location
from apps.inventory.tests.placements import test_api_actions as base
from apps.inventory.tests.stock.api_base import (
    UNAUTHENTICATED,
    details,
)
from apps.inventory.tests.stock.base import make_stock_item
from apps.inventory.tests.warehouses.api_base import client_for
from apps.inventory.tests.warehouses.base import make_warehouse

ADJUST = "inventory.stock.adjust"
VIEW = "inventory.stock.view"
MANAGE = "inventory.warehouse.manage"
FIELDS = {"stock_item_id", "quantity", "placed", "unplaced", "placements"}


class CodeBase(base.ActionBase):
    def code_body(self, code="A-1", quantity="1", **extra):
        body = {"location_code": code, "quantity": quantity}
        body.update(extra)
        return body

    def post_code(self, code="A-1", quantity="1", client=None, **extra):
        body = self.code_body(code, quantity, **extra)
        return self.send("place", body, client)

    def locations(self):
        return WarehouseLocation.objects.filter(warehouse=self.wh)

    def has_code(self, code):
        return self.locations().filter(code=code).exists()


class PlaceBodyShapeTests(CodeBase):
    def test_id_with_create_false_still_works(self):
        body = {
            "location": self.a.pk,
            "quantity": "2",
            "create_if_missing": False,
        }
        response = self.send("place", body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.qty(self.a), Decimal("2"))

    def test_id_with_create_true_is_rejected(self):
        body = {
            "location": self.a.pk,
            "quantity": "2",
            "create_if_missing": True,
        }
        response = self.send("place", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("create_if_missing", details(response))
        self.assertEqual(self.qty(self.a), Decimal("0"))

    def test_neither_location_nor_code_is_rejected(self):
        response = self.send("place", {"quantity": "1"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", details(response))

    def test_both_location_and_code_is_rejected(self):
        body = self.code_body("A-1", "1", location=self.a.pk)
        response = self.send("place", body)
        self.assertEqual(response.status_code, 400)
        self.assertIn("location", details(response))
        self.assertEqual(self.qty(self.a), Decimal("0"))

    def test_unknown_field_is_rejected(self):
        response = self.post_code("A-1", "1", color="red")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.qty(self.a), Decimal("0"))

    def test_create_flag_must_be_boolean(self):
        response = self.post_code("A-1", "1", create_if_missing="maybe")
        self.assertEqual(response.status_code, 400)
        self.assertIn("create_if_missing", details(response))

    def test_blank_code_is_rejected(self):
        response = self.post_code("", "1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_code", details(response))

    def test_item_404_comes_before_body_check(self):
        response = self.send("place", {}, item_id=999999)
        self.assertEqual(response.status_code, 404)


class PlaceByCodeTests(CodeBase):
    def test_existing_code_places_units(self):
        response = self.post_code("A-1", "3")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertEqual(self.qty(self.a), Decimal("3"))
        row = response.data["placements"][0]
        self.assertEqual(row["location"]["code"], "A-1")

    def test_code_ignores_case_and_leading_zeros(self):
        response = self.post_code("a-01", "3")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.qty(self.a), Decimal("3"))
        self.assertEqual(self.locations().count(), 2)

    def test_missing_code_is_rejected_without_creating(self):
        response = self.post_code("N-7", "1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_code", details(response))
        self.assertFalse(self.has_code("N-7"))

    def test_too_long_code_is_rejected(self):
        response = self.post_code("A" * 33, "1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_code", details(response))

    def test_inactive_location_is_rejected(self):
        self.a.is_active = False
        self.a.save()
        response = self.post_code("A-1", "1")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.qty(self.a), Decimal("0"))

    def test_code_of_other_warehouse_is_not_found(self):
        second = make_warehouse(self.store, "Second")
        make_location(second, "Z-1")
        response = self.post_code("Z-1", "1")
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_code", details(response))
        self.assertFalse(self.has_code("Z-1"))

    def test_inactive_warehouse_is_rejected(self):
        self.wh.is_active = False
        self.wh.save()
        response = self.post_code("A-1", "1")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.qty(self.a), Decimal("0"))

    def test_central_row_is_rejected(self):
        central = make_warehouse(None, "Central")
        item = make_stock_item(
            central, self.variant, owner=self.store, quantity=Decimal("5")
        )
        body = self.code_body("C-1", "1", create_if_missing=True)
        response = self.send("place", body, item_id=item.pk)
        self.assertEqual(response.status_code, 400)
        rows = WarehouseLocation.objects.filter(warehouse=central)
        self.assertEqual(rows.count(), 0)

    def test_too_many_units_is_rejected(self):
        response = self.post_code("A-1", "11")
        self.assertEqual(response.status_code, 400)
        self.assertIn("quantity", details(response))
        self.assertEqual(self.qty(self.a), Decimal("0"))

    def test_rejected_units_leave_no_new_location(self):
        response = self.post_code("N-7", "11", create_if_missing=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn("quantity", details(response))
        self.assertFalse(self.has_code("N-7"))


class CreateIfMissingTests(CodeBase):
    def test_owner_creates_and_places(self):
        response = self.post_code("n-7", "3", create_if_missing=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), FIELDS)
        self.assertTrue(self.has_code("N-7"))
        row = response.data["placements"][0]
        self.assertEqual(row["location"]["code"], "N-7")
        created = self.locations().get(code="N-7")
        self.assertEqual(self.qty(created), Decimal("3"))

    def test_placement_is_audited(self):
        self.post_code("N-7", "3", create_if_missing=True)
        logs = AuditLog.objects.filter(action="stock_placement.placed")
        self.assertEqual(logs.count(), 1)

    def test_existing_code_is_reused(self):
        response = self.post_code("A-1", "2", create_if_missing=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.locations().count(), 2)
        self.assertEqual(self.qty(self.a), Decimal("2"))

    def test_repeat_creates_one_location(self):
        first = self.post_code("n-7", "1", create_if_missing=True)
        second = self.post_code("N-07", "1", create_if_missing=True)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(self.locations().count(), 3)
        created = self.locations().get(code="N-7")
        self.assertEqual(self.qty(created), Decimal("2"))

    def test_same_code_in_other_warehouse_makes_a_new_one(self):
        second = make_warehouse(self.store, "Second")
        other = make_location(second, "Z-1")
        response = self.post_code("Z-1", "1", create_if_missing=True)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.has_code("Z-1"))
        self.assertEqual(other.warehouse_id, second.pk)
        self.assertEqual(second.locations.count(), 1)

    def test_inactive_warehouse_does_not_create(self):
        self.wh.is_active = False
        self.wh.save()
        response = self.post_code("N-7", "1", create_if_missing=True)
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.has_code("N-7"))

    def test_invalid_code_does_not_create(self):
        response = self.post_code("A" * 33, "1", create_if_missing=True)
        self.assertEqual(response.status_code, 400)
        self.assertIn("location_code", details(response))
        self.assertEqual(self.locations().count(), 2)


class CreatePermissionTests(CodeBase):
    def test_member_without_manage_cannot_create(self):
        user, _ = add_member(self.store, [ADJUST])
        response = self.post_code(
            "N-7", "1", client_for(user), create_if_missing=True
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("create_if_missing", details(response))
        self.assertFalse(self.has_code("N-7"))

    def test_member_without_manage_can_reuse_existing_code(self):
        user, _ = add_member(self.store, [ADJUST])
        response = self.post_code(
            "A-1", "2", client_for(user), create_if_missing=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.qty(self.a), Decimal("2"))

    def test_member_without_manage_can_place_by_code(self):
        user, _ = add_member(self.store, [ADJUST])
        response = self.post_code("A-1", "2", client_for(user))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.qty(self.a), Decimal("2"))

    def test_member_with_manage_can_create(self):
        user, _ = add_member(self.store, [ADJUST, MANAGE])
        response = self.post_code(
            "N-7", "1", client_for(user), create_if_missing=True
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.has_code("N-7"))

    def test_viewer_gets_403(self):
        user, _ = add_member(self.store, [VIEW])
        response = self.post_code(
            "A-1", "1", client_for(user), create_if_missing=True
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(self.qty(self.a), Decimal("0"))

    def test_stranger_gets_404(self):
        other_owner, _ = make_store()
        response = self.post_code("A-1", "1", client_for(other_owner))
        self.assertEqual(response.status_code, 404)

    def test_anonymous_is_rejected(self):
        response = self.post_code("A-1", "1", client_for())
        self.assertIn(response.status_code, UNAUTHENTICATED)