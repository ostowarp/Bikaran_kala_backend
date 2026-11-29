from django.db import transaction

from apps.catalog.common.images import LOGO_MAX_BYTES, clean_image
from apps.core.audit import log_event

STAMP_UPDATED = "store.stamp_updated"
STAMP_REMOVED = "store.stamp_removed"


def update_stamp(*, actor, store, stamp):
    """مهر فروشگاه را می‌گذارد یا جایگزین می‌کند.

    فایل قبلی فقط بعد از موفقیت ذخیره (on_commit) پاک می‌شود.
    """
    file = clean_image(stamp, max_bytes=LOGO_MAX_BYTES, label="مهر")
    old_name = store.stamp.name
    storage = store.stamp.storage
    store.stamp.save(file.name, file, save=False)
    store.save(update_fields=["stamp", "updated_at"])
    if old_name:
        transaction.on_commit(lambda: storage.delete(old_name))
    log_event(action=STAMP_UPDATED, actor=actor, store=store, target=store)
    return store


def remove_stamp(*, actor, store):
    """مهر فروشگاه را برمی‌دارد و فایلش را بعد از commit پاک می‌کند."""
    name = store.stamp.name
    storage = store.stamp.storage
    store.stamp.name = ""
    store.save(update_fields=["stamp", "updated_at"])
    transaction.on_commit(lambda: storage.delete(name))
    log_event(action=STAMP_REMOVED, actor=actor, store=store, target=store)
    return store
