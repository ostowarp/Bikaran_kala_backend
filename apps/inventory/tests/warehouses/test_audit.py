from django.test import TestCase
from rest_framework.exceptions import ValidationError

from apps.access.factories import make_store
from apps.core.models import AuditLog
from apps.inventory.warehouses import services
from apps.inventory.warehouses.rules import max_warehouses_for

from .base import ADDRESS, fill_warehouses, make_warehouse


def create(actor, store, name="Main", **over):
    return services.create_warehouse(
        actor=actor, store=store, name=name, **{**ADDRESS, **over}
    )


def logs(action=None):
    queryset = AuditLog.objects.filter(action__startswith="warehouse.")
    if action:
        queryset = queryset.filter(action=action)
    return queryset


class WarehouseLogTests(TestCase):
    def setUp(self):
        self.owner, self.store = make_store()

    def test_create_log_has_full_shape(self):
        warehouse = create(self.owner, self.store)
        log = logs().get()
        self.assertEqual(log.action, services.CREATED)
        self.assertEqual(log.actor_id, self.owner.pk)
        self.assertEqual(log.store_id, self.store.pk)
        self.assertEqual(log.target_type, "inventory.warehouse")
        self.assertEqual(log.target_id, str(warehouse.pk))
        self.assertEqual(
            log.metadata, {"warehouse_id": warehouse.pk, "is_default": True}
        )

    def test_second_create_log_says_not_default(self):
        create(self.owner, self.store, "A")
        second = create(self.owner, self.store, "B")
        log = logs(services.CREATED).get(target_id=str(second.pk))
        self.assertFalse(log.metadata["is_default"])

    def test_central_create_log_has_no_store(self):
        create(self.owner, None)
        self.assertIsNone(logs().get().store_id)

    def test_create_without_actor_logs_empty_actor(self):
        create(None, self.store)
        self.assertIsNone(logs().get().actor_id)

    def test_update_logs_only_changed_field_names(self):
        warehouse = create(self.owner, self.store)
        services.update_warehouse(
            actor=self.owner,
            warehouse=warehouse,
            changes={"name": "New", "city": "شیراز", "province": ADDRESS["province"]},
        )
        log = logs(services.UPDATED).get()
        self.assertEqual(sorted(log.metadata["fields"]), ["city", "name"])
        self.assertEqual(log.metadata["warehouse_id"], warehouse.pk)

    def test_update_without_change_writes_no_log(self):
        warehouse = create(self.owner, self.store)
        services.update_warehouse(
            actor=self.owner, warehouse=warehouse, changes={"name": warehouse.name}
        )
        self.assertEqual(logs(services.UPDATED).count(), 0)

    def test_deactivate_and_activate_each_write_one_log(self):
        warehouse = make_warehouse(self.store, "B")
        services.deactivate_warehouse(actor=self.owner, warehouse=warehouse)
        services.activate_warehouse(actor=self.owner, warehouse=warehouse)
        off = logs(services.DEACTIVATED).get()
        on = logs(services.ACTIVATED).get()
        self.assertEqual(off.metadata, {"warehouse_id": warehouse.pk})
        self.assertEqual(on.metadata, {"warehouse_id": warehouse.pk})
        self.assertEqual(on.store_id, self.store.pk)

    def test_repeated_activate_writes_no_log(self):
        warehouse = make_warehouse(self.store, "B")
        services.activate_warehouse(actor=self.owner, warehouse=warehouse)
        self.assertEqual(logs().count(), 0)

    def test_repeated_deactivate_writes_no_log(self):
        warehouse = make_warehouse(self.store, "B")
        services.deactivate_warehouse(actor=self.owner, warehouse=warehouse)
        services.deactivate_warehouse(actor=self.owner, warehouse=warehouse)
        self.assertEqual(logs(services.DEACTIVATED).count(), 1)

    def test_set_default_writes_one_log(self):
        make_warehouse(self.store, "A", is_default=True)
        other = make_warehouse(self.store, "B")
        services.set_default_warehouse(actor=self.owner, warehouse=other)
        log = logs(services.DEFAULT_CHANGED).get()
        self.assertEqual(log.metadata, {"warehouse_id": other.pk})
        self.assertEqual(log.target_id, str(other.pk))

    def test_set_default_on_current_default_writes_no_log(self):
        current = make_warehouse(self.store, "A", is_default=True)
        services.set_default_warehouse(actor=self.owner, warehouse=current)
        self.assertEqual(logs().count(), 0)

    def test_failed_deactivate_of_default_writes_no_log(self):
        current = make_warehouse(self.store, "A", is_default=True)
        with self.assertRaises(ValidationError):
            services.deactivate_warehouse(actor=self.owner, warehouse=current)
        self.assertEqual(logs().count(), 0)

    def test_failed_set_default_of_inactive_writes_no_log(self):
        inactive = make_warehouse(self.store, "B", is_active=False)
        with self.assertRaises(ValidationError):
            services.set_default_warehouse(actor=self.owner, warehouse=inactive)
        self.assertEqual(logs().count(), 0)

    def test_limit_failure_writes_no_log(self):
        fill_warehouses(self.store, max_warehouses_for(self.store))
        with self.assertRaises(ValidationError):
            create(self.owner, self.store, "Extra")
        self.assertEqual(logs().count(), 0)

    def test_duplicate_name_failure_writes_no_log(self):
        create(self.owner, self.store, "Main")
        with self.assertRaises(ValidationError):
            create(self.owner, self.store, "Main")
        self.assertEqual(logs().count(), 1)

    def test_metadata_never_holds_name_or_address(self):
        warehouse = create(
            self.owner, self.store, "انبار ویژه", address="کوچه پنهان"
        )
        services.update_warehouse(
            actor=self.owner, warehouse=warehouse, changes={"city": "شیراز"}
        )
        text = " ".join(str(log.metadata) for log in logs())
        for secret in ("انبار ویژه", "کوچه پنهان", "شیراز"):
            self.assertNotIn(secret, text)