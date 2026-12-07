"""Platform admin API of stocktakes: submit, cancel, reject and apply."""

from decimal import Decimal

from apps.access.factories import add_platform_member
from apps.core.models import AuditLog
from apps.inventory.models import StockItem
from apps.inventory.stock import services as stock_services
from apps.inventory.stocktakes import services
from apps.inventory.tests.stock.api_base import UNAUTHENTICATED, details
from apps.inventory.tests.stocktakes.flow_base import StocktakeFlowBase
from apps.inventory.tests.warehouses.api_base import client_for

ADJUST = "platform.inventory.stock.adjust"
VIEW = "platform.inventory.stock.view"
REASON = "دلیل کافی است"
MISSING_ID = 99999999
BODIES = {
    "submit": {},
    "cancel": {},
    "reject": {"reason": REASON},
    "apply": {},
}
ACTIONS = tuple(BODIES)


def action_url(stocktake_id, action):
    return f"/api/v1/admin/stocktakes/{stocktake_id}/{action}/"


class AdminStatusApiBase(StocktakeFlowBase):
    """Seller warehouse: 10 of self.variant and 4 of self.second, one open
    count. Central warehouse: 5 platform units, one open count."""

    def setUp(self):
        super().setUp()
        self.staff, _ = add_platform_member([ADJUST, VIEW])
        self.admin_client = client_for(self.staff)
        self.stock(self.wh, "10")
        self.second = self.extra_variant()
        self.stock(self.wh, "4", self.second)
        self.stocktake = self.start()
        self.first_line = self.line(self.stocktake)
        self.second_line = self.line(self.stocktake, self.second)
        self.platform_stock(self.central, "5")
        self.central_stocktake = services.start_stocktake(
            actor=self.admin, warehouse=self.central, kind="full"
        )
        self.central_line = self.central_stocktake.lines.get()

    def post(self, action, body=None, client=None, stocktake_id=None):
        url = action_url(stocktake_id or self.stocktake.pk, action)
        data = BODIES[action] if body is None else body
        return (client or self.admin_client).post(url, data, format="json")

    def quantity(self, variant=None):
        item = StockItem.objects.get(
            warehouse=self.wh,
            variant=variant or self.variant,
            owner=self.store,
        )
        return item.quantity

    def central_quantity(self):
        return StockItem.objects.get(warehouse=self.central).quantity

    def count_matching(self):
        self.count(
            self.stocktake,
            (self.first_line, "10"),
            (self.second_line, "4"),
        )

    def count_differences(self):
        """First line lost 2 (10 to 8), second line gained 2 (4 to 6)."""
        self.count(
            self.stocktake,
            (self.first_line, "8", "دو بسته خراب"),
            (self.second_line, "6", "دو بسته پیدا شد"),
        )

    def submit_now(self):
        services.submit_stocktake(actor=self.owner, stocktake=self.stocktake)

    def submitted(self, differences=False):
        if differences:
            self.count_differences()
        else:
            self.count_matching()
        self.submit_now()

    def central_submitted(self, counted="5", note=""):
        entry = (self.central_line, counted)
        if note:
            entry = (self.central_line, counted, note)
        self.count(self.central_stocktake, entry)
        services.submit_stocktake(
            actor=self.admin, stocktake=self.central_stocktake
        )

    def status_now(self):
        return self.reload(self.stocktake).status

    def central_status(self):
        return self.reload(self.central_stocktake).status

    def assert_failed(self, response, field, expected_status):
        self.assertEqual(response.status_code, 400)
        self.assertIn(field, details(response))
        self.assertEqual(self.status_now(), expected_status)

    def assert_stock_untouched(self):
        self.assertEqual(self.quantity(), Decimal("10"))
        self.assertEqual(self.quantity(self.second), Decimal("4"))
        self.assertEqual(self.moves(self.stocktake), [])

    def bump_first_stock(self):
        """A real ledger movement after the start: the snapshot is stale."""
        stock_services.adjust_stock(
            actor=self.owner,
            store=self.store,
            warehouse=self.wh,
            variant=self.variant,
            change=Decimal("1"),
            reason="stale test",
        )


class AdminSubmitTests(AdminStatusApiBase):
    def test_submit_moves_to_submitted(self):
        self.count_matching()
        response = self.post("submit")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "submitted")
        self.assertEqual(response.data["submitted_by_id"], self.staff.pk)
        self.assertIsNotNone(response.data["submitted_at"])
        self.assertEqual(response.data["line_count"], 2)
        self.assertEqual(response.data["counted_count"], 2)
        self.assertEqual(response.data["discrepancy_count"], 0)
        self.assertEqual(self.status_now(), "submitted")

    def test_submit_with_explained_discrepancy(self):
        self.count_differences()
        response = self.post("submit")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["discrepancy_count"], 2)
        self.assertEqual(self.status_now(), "submitted")

    def test_submit_does_not_touch_stock(self):
        self.count_differences()
        self.post("submit")
        self.assert_stock_untouched()

    def test_submit_with_uncounted_line_is_rejected(self):
        self.count(self.stocktake, (self.first_line, "10"))
        response = self.post("submit")
        self.assert_failed(response, "lines", "counting")

    def test_discrepancy_without_note_is_rejected(self):
        self.count(
            self.stocktake,
            (self.first_line, "8"),
            (self.second_line, "4"),
        )
        response = self.post("submit")
        self.assert_failed(response, "lines", "counting")

    def test_submit_twice_gives_status_error(self):
        self.count_matching()
        self.assertEqual(self.post("submit").status_code, 200)
        response = self.post("submit")
        self.assert_failed(response, "status", "submitted")

    def test_submit_with_any_body_key_is_rejected(self):
        self.count_matching()
        response = self.post("submit", {"x": 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.status_now(), "counting")

    def test_submit_a_central_stocktake(self):
        self.count(self.central_stocktake, (self.central_line, "5"))
        response = self.post(
            "submit", stocktake_id=self.central_stocktake.pk
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.central_stocktake.pk)
        self.assertEqual(response.data["status"], "submitted")
        self.assertEqual(response.data["submitted_by_id"], self.staff.pk)
        self.assertEqual(self.central_status(), "submitted")
        self.assertEqual(self.status_now(), "counting")


class AdminCancelTests(AdminStatusApiBase):
    def test_cancel_from_counting(self):
        response = self.post("cancel")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "cancelled")
        self.assertEqual(response.data["cancelled_by_id"], self.staff.pk)
        self.assertIsNotNone(response.data["cancelled_at"])
        self.assertEqual(self.status_now(), "cancelled")

    def test_cancel_from_submitted(self):
        self.submitted()
        response = self.post("cancel")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "cancelled")
        self.assertEqual(self.status_now(), "cancelled")

    def test_cancelled_stocktake_cannot_be_applied(self):
        self.submitted(differences=True)
        self.post("cancel")
        response = self.post("apply")
        self.assert_failed(response, "status", "cancelled")
        self.assert_stock_untouched()

    def test_cancel_twice_gives_status_error(self):
        self.assertEqual(self.post("cancel").status_code, 200)
        response = self.post("cancel")
        self.assert_failed(response, "status", "cancelled")

    def test_cancel_with_any_body_key_is_rejected(self):
        response = self.post("cancel", {"x": 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.status_now(), "counting")

    def test_cancel_frees_the_open_slot(self):
        self.post("cancel")
        fresh = self.start()
        self.assertEqual(fresh.status, "counting")

    def test_cancel_a_central_stocktake(self):
        response = self.post(
            "cancel", stocktake_id=self.central_stocktake.pk
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], self.central_stocktake.pk)
        self.assertEqual(response.data["status"], "cancelled")
        self.assertEqual(response.data["cancelled_by_id"], self.staff.pk)
        self.assertEqual(self.central_status(), "cancelled")
        self.assertEqual(self.status_now(), "counting")


class AdminRejectTests(AdminStatusApiBase):
    def test_reject_submitted_with_reason(self):
        self.submitted(differences=True)
        response = self.post("reject", {"reason": "شمارش دوباره لازم است"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "rejected")
        self.assertEqual(
            response.data["rejection_reason"], "شمارش دوباره لازم است"
        )
        self.assertEqual(response.data["rejected_by_id"], self.staff.pk)
        self.assertIsNotNone(response.data["rejected_at"])
        self.assert_stock_untouched()

    def test_reject_from_counting_gives_status_error(self):
        response = self.post("reject")
        self.assert_failed(response, "status", "counting")

    def test_reject_without_reason_is_rejected(self):
        self.submitted()
        response = self.post("reject", {})
        self.assert_failed(response, "reason", "submitted")

    def test_reject_with_short_reason_is_rejected(self):
        self.submitted()
        response = self.post("reject", {"reason": "بد"})
        self.assert_failed(response, "reason", "submitted")

    def test_reject_with_blank_reason_is_rejected(self):
        self.submitted()
        for value in ("", "   "):
            with self.subTest(value=value):
                response = self.post("reject", {"reason": value})
                self.assert_failed(response, "reason", "submitted")

    def test_reject_with_too_long_reason_is_rejected(self):
        self.submitted()
        response = self.post("reject", {"reason": "ا" * 201})
        self.assert_failed(response, "reason", "submitted")

    def test_reject_with_unknown_key_is_rejected(self):
        self.submitted()
        response = self.post("reject", {"reason": REASON, "x": 1})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.status_now(), "submitted")

    def test_rejected_stocktake_is_final(self):
        self.submitted(differences=True)
        self.assertEqual(self.post("reject").status_code, 200)
        for action in ("apply", "cancel", "reject", "submit"):
            with self.subTest(action=action):
                response = self.post(action)
                self.assert_failed(response, "status", "rejected")
        self.assert_stock_untouched()


class AdminApplyTests(AdminStatusApiBase):
    def test_full_flow_writes_the_differences(self):
        self.submitted(differences=True)
        response = self.post("apply")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "applied")
        self.assertEqual(response.data["applied_by_id"], self.staff.pk)
        self.assertIsNotNone(response.data["applied_at"])
        self.assertEqual(self.quantity(), Decimal("8"))
        self.assertEqual(self.quantity(self.second), Decimal("6"))
        moves = self.moves(self.stocktake)
        self.assertEqual(len(moves), 2)
        self.assertEqual(
            sorted(move.kind for move in moves), ["count_in", "count_out"]
        )
        for move in moves:
            self.assertEqual(move.reference_type, "inventory.stocktake")
            self.assertEqual(move.reference_id, str(self.stocktake.pk))

    def test_matching_lines_make_no_movement(self):
        self.submitted()
        response = self.post("apply")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "applied")
        self.assert_stock_untouched()

    def test_apply_from_counting_gives_status_error(self):
        self.count_differences()
        response = self.post("apply")
        self.assert_failed(response, "status", "counting")
        self.assert_stock_untouched()

    def test_stale_stock_rejects_everything(self):
        self.submitted(differences=True)
        self.bump_first_stock()
        response = self.post("apply")
        self.assert_failed(response, "lines", "submitted")
        self.assertEqual(self.quantity(), Decimal("11"))
        self.assertEqual(self.quantity(self.second), Decimal("4"))
        self.assertEqual(self.moves(self.stocktake), [])
        applied = AuditLog.objects.filter(action="stocktake.applied")
        self.assertEqual(applied.count(), 0)

    def test_stale_line_blocks_the_other_lines_too(self):
        self.count(
            self.stocktake,
            (self.first_line, "10"),
            (self.second_line, "6", "دو بسته پیدا شد"),
        )
        self.submit_now()
        self.bump_first_stock()
        response = self.post("apply")
        self.assert_failed(response, "lines", "submitted")
        self.assertEqual(self.quantity(self.second), Decimal("4"))
        self.assertEqual(self.moves(self.stocktake), [])

    def test_apply_twice_gives_status_error(self):
        self.submitted(differences=True)
        self.assertEqual(self.post("apply").status_code, 200)
        response = self.post("apply")
        self.assert_failed(response, "status", "applied")
        self.assertEqual(len(self.moves(self.stocktake)), 2)
        self.assertEqual(self.quantity(), Decimal("8"))

    def test_partial_stocktake_changes_only_its_lines(self):
        services.cancel_stocktake(actor=self.owner, stocktake=self.stocktake)
        partial = self.start(
            kind="partial",
            lines=[{"variant": self.variant, "owner": self.store}],
        )
        line = self.line(partial)
        self.count(partial, (line, "7", "سه عدد کم شده"))
        services.submit_stocktake(actor=self.owner, stocktake=partial)
        response = self.post("apply", stocktake_id=partial.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.quantity(), Decimal("7"))
        self.assertEqual(self.quantity(self.second), Decimal("4"))
        self.assertEqual(len(self.moves(partial)), 1)

    def test_apply_a_central_stocktake(self):
        self.central_submitted("3", "دو عدد کم شد")
        response = self.post("apply", stocktake_id=self.central_stocktake.pk)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["status"], "applied")
        self.assertEqual(response.data["applied_by_id"], self.staff.pk)
        self.assertEqual(self.central_quantity(), Decimal("3"))
        moves = self.moves(self.central_stocktake)
        self.assertEqual([move.kind for move in moves], ["count_out"])
        self.assertEqual(self.status_now(), "counting")
        self.assert_stock_untouched()

    def test_actor_ids_are_the_real_staff(self):
        submitter, _ = add_platform_member([ADJUST])
        applier, _ = add_platform_member([ADJUST])
        self.count_differences()
        sent = self.post("submit", client=client_for(submitter))
        self.assertEqual(sent.status_code, 200)
        self.assertEqual(sent.data["submitted_by_id"], submitter.pk)
        done = self.post("apply", client=client_for(applier))
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.data["submitted_by_id"], submitter.pk)
        self.assertEqual(done.data["applied_by_id"], applier.pk)

    def test_each_successful_step_is_logged_once(self):
        self.count_differences()
        self.post("submit")
        self.post("apply")
        for action in ("stocktake.submitted", "stocktake.applied"):
            with self.subTest(action=action):
                logs = AuditLog.objects.filter(action=action)
                self.assertEqual(logs.count(), 1)

    def test_logs_of_a_seller_stocktake_have_staff_and_store(self):
        self.count_differences()
        self.post("submit")
        self.post("apply")
        for action in ("stocktake.submitted", "stocktake.applied"):
            with self.subTest(action=action):
                log = AuditLog.objects.get(action=action)
                self.assertEqual(log.actor_id, self.staff.pk)
                self.assertEqual(log.store_id, self.store.pk)

    def test_logs_of_a_central_stocktake_have_staff_and_no_store(self):
        self.central_submitted("3", "دو عدد کم شد")
        self.post("apply", stocktake_id=self.central_stocktake.pk)
        log = AuditLog.objects.get(action="stocktake.applied")
        self.assertEqual(log.actor_id, self.staff.pk)
        self.assertIsNone(log.store_id)

    def test_apply_frees_the_open_slot(self):
        self.submitted()
        self.post("apply")
        fresh = self.start()
        self.assertEqual(fresh.status, "counting")

    def test_the_whole_flow_through_the_api(self):
        url = action_url(self.stocktake.pk, "counts")
        entries = [
            {"line_id": self.first_line.pk, "counted_quantity": "8",
             "note": "دو بسته خراب"},
            {"line_id": self.second_line.pk, "counted_quantity": "4"},
        ]
        counted = self.admin_client.put(
            url, {"counts": entries}, format="json"
        )
        self.assertEqual(counted.status_code, 200)
        self.assertEqual(self.post("submit").status_code, 200)
        done = self.post("apply")
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.data["status"], "applied")
        self.assertEqual(self.quantity(), Decimal("8"))
        self.assertEqual(self.quantity(self.second), Decimal("4"))
        self.assertEqual(len(self.moves(self.stocktake)), 1)


class AdminIdentityTests(AdminStatusApiBase):
    def test_the_seller_does_not_see_the_platform_staff(self):
        self.count_differences()
        self.post("submit")
        self.post("apply")
        admin_url = f"/api/v1/admin/stocktakes/{self.stocktake.pk}/"
        url = "/api/v1/stores/{}/stocktakes/{}/".format(
            self.store.pk, self.stocktake.pk
        )
        seller = self.client.get(url)
        platform = self.admin_client.get(admin_url)
        self.assertEqual(seller.status_code, 200)
        self.assertIsNone(seller.data["submitted_by_id"])
        self.assertIsNone(seller.data["applied_by_id"])
        self.assertEqual(platform.data["submitted_by_id"], self.staff.pk)
        self.assertEqual(platform.data["applied_by_id"], self.staff.pk)


class AdminStatusSecurityTests(AdminStatusApiBase):
    def test_staff_with_view_permission_only_gets_403(self):
        viewer, _ = add_platform_member([VIEW])
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.post(action, client=client_for(viewer))
                self.assertEqual(response.status_code, 403)
        self.assertEqual(self.status_now(), "counting")

    def test_store_owner_gets_403(self):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.post(action, client=self.client)
                self.assertEqual(response.status_code, 403)
        self.assertEqual(self.status_now(), "counting")

    def test_plain_user_gets_403(self):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.post(action, client=client_for(self.admin))
                self.assertEqual(response.status_code, 403)
        self.assertEqual(self.status_now(), "counting")

    def test_staff_with_adjust_permission_alone_can_act(self):
        staff, _ = add_platform_member([ADJUST])
        response = self.post("cancel", client=client_for(staff))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.status_now(), "cancelled")

    def test_missing_stocktake_gets_404(self):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.post(action, stocktake_id=MISSING_ID)
                self.assertEqual(response.status_code, 404)

    def test_permission_comes_before_stocktake_and_body(self):
        viewer, _ = add_platform_member([VIEW])
        bad = {"x": 1}
        for action in ACTIONS:
            with self.subTest(action=action):
                denied = self.post(
                    action, bad, client=client_for(viewer),
                    stocktake_id=MISSING_ID,
                )
                missing = self.post(action, bad, stocktake_id=MISSING_ID)
                invalid = self.post(action, bad)
                self.assertEqual(denied.status_code, 403)
                self.assertEqual(missing.status_code, 404)
                self.assertEqual(invalid.status_code, 400)
        self.assertEqual(self.status_now(), "counting")

    def test_unauthenticated_user_is_rejected(self):
        for action in ACTIONS:
            with self.subTest(action=action):
                response = self.post(action, client=client_for())
                self.assertIn(response.status_code, UNAUTHENTICATED)
        self.assertEqual(self.status_now(), "counting")

    def test_wrong_methods_get_405(self):
        for action in ACTIONS:
            url = action_url(self.stocktake.pk, action)
            for method in ("get", "put", "patch", "delete"):
                with self.subTest(action=action, method=method):
                    response = getattr(self.admin_client, method)(url)
                    self.assertEqual(response.status_code, 405)
        self.assertEqual(self.status_now(), "counting")

    def test_multipart_is_rejected(self):
        for action in ACTIONS:
            url = action_url(self.stocktake.pk, action)
            with self.subTest(action=action):
                response = self.admin_client.post(
                    url, {"reason": REASON}, format="multipart"
                )
                self.assertEqual(response.status_code, 415)
        self.assertEqual(self.status_now(), "counting")