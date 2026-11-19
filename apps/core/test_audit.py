from django.db import transaction
from django.test import RequestFactory, TestCase

from apps.access.factories import make_store, make_user
from apps.core.audit import get_client_ip, log_event
from apps.core.models import AuditLog


class AuditLogTests(TestCase):
    def test_log_event_stores_all_fields(self):
        owner, store = make_store()
        log = log_event(
            action="store.updated",
            actor=owner,
            store=store,
            target=store,
            metadata={"field": "name"},
            ip_address="1.2.3.4",
        )
        log.refresh_from_db()
        self.assertEqual(log.action, "store.updated")
        self.assertEqual(log.actor, owner)
        self.assertEqual(log.store_id, store.pk)
        self.assertEqual(log.target_type, "stores.store")
        self.assertEqual(log.target_id, str(store.pk))
        self.assertEqual(log.metadata, {"field": "name"})
        self.assertEqual(log.ip_address, "1.2.3.4")

    def test_actor_and_store_are_optional(self):
        log = log_event(action="system.started")
        self.assertIsNone(log.actor)
        self.assertIsNone(log.store_id)
        self.assertEqual(log.metadata, {})

    def test_empty_action_rejected(self):
        with self.assertRaises(ValueError):
            log_event(action="")

    def test_secret_metadata_keys_rejected(self):
        with self.assertRaises(ValueError):
            log_event(action="x.y", metadata={"password": "123"})
        with self.assertRaises(ValueError):
            log_event(action="x.y", metadata={"Invite_Token": "abc"})
        self.assertEqual(AuditLog.objects.count(), 0)

    def test_log_cannot_be_updated(self):
        log = log_event(action="x.y")
        log.action = "x.changed"
        with self.assertRaises(RuntimeError):
            log.save()

    def test_log_cannot_be_deleted(self):
        log = log_event(action="x.y")
        with self.assertRaises(RuntimeError):
            log.delete()
        self.assertEqual(AuditLog.objects.count(), 1)

    def test_log_survives_actor_deletion(self):
        user = make_user()
        log = log_event(action="x.y", actor=user)
        user.delete()
        log.refresh_from_db()
        self.assertIsNone(log.actor)

    def test_client_ip_uses_remote_addr_only(self):
        request = RequestFactory().get(
            "/", REMOTE_ADDR="1.2.3.4", HTTP_X_FORWARDED_FOR="9.9.9.9"
        )
        self.assertEqual(get_client_ip(request), "1.2.3.4")

    def test_log_rolled_back_with_failed_transaction(self):
        try:
            with transaction.atomic():
                log_event(action="x.y")
                raise RuntimeError("boom")
        except RuntimeError:
            pass
        self.assertEqual(AuditLog.objects.count(), 0)