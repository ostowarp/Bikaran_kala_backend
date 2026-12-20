"""Copy the Tipax states and cities into our cache tables.

The network calls are made first and never inside a transaction. Only
when both lists are read and checked, one transaction replaces the
cache. A bad or empty answer stores nothing.
"""

from django.db import transaction
from django.utils import timezone

from apps.core.audit import log_event
from apps.pricing.models import TipaxCity, TipaxSettings, TipaxState

from .client import TipaxClient
from .errors import (
    TipaxBadResponseError,
    TipaxNotConfiguredError,
    TipaxSettingsChangedError,
)
from .normalize import normalize_title

SETTINGS_ID = 1
LOCATIONS_SYNCED = "pricing.tipax_locations_synced"
TITLE_MAX_LENGTH = 100
ID_MIN = -2147483648
ID_MAX = 2147483647
STATE_FIELDS = ("title", "search_title")
CITY_FIELDS = ("tipax_state_id", "title", "search_title")
BATCH_SIZE = 500


def _bad(message):
    error = TipaxBadResponseError()
    error.upstream_message = message
    return error


def _clean_id(value, label):
    if isinstance(value, bool) or not isinstance(value, int):
        raise _bad("%s is not an integer" % label)
    if not ID_MIN <= value <= ID_MAX:
        raise _bad("%s is out of range" % label)
    return value


def _clean_state_id(value):
    if value is None or value == "":
        return None
    return _clean_id(value, "stateId")


def _clean_items(items, kind, with_state):
    """Check one list and return rows ready to be stored."""
    if not items:
        raise _bad("no %s in the answer" % kind)
    seen = set()
    cleaned = []
    for item in items:
        tipax_id = _clean_id(item.get("id"), "id")
        if tipax_id in seen:
            raise _bad("duplicate %s id" % kind)
        seen.add(tipax_id)
        title = item.get("title")
        title = title.strip() if isinstance(title, str) else ""
        search_title = normalize_title(title)
        if not search_title:
            raise _bad("%s %s has no title" % (kind, tipax_id))
        if len(title) > TITLE_MAX_LENGTH:
            raise _bad("%s %s title is too long" % (kind, tipax_id))
        row = {
            "tipax_id": tipax_id,
            "title": title,
            "search_title": search_title,
        }
        if with_state:
            row["tipax_state_id"] = _clean_state_id(item.get("stateId"))
        cleaned.append(row)
    return cleaned


def _apply(model, items, fields):
    """Insert new rows, update changed rows, delete rows that are gone."""
    existing = {obj.tipax_id: obj for obj in model.objects.all()}
    created = []
    changed = []
    for item in items:
        obj = existing.pop(item["tipax_id"], None)
        if obj is None:
            created.append(model(**item))
        elif any(getattr(obj, name) != item[name] for name in fields):
            for name in fields:
                setattr(obj, name, item[name])
            changed.append(obj)
    if created:
        model.objects.bulk_create(created, batch_size=BATCH_SIZE)
    if changed:
        model.objects.bulk_update(changed, fields, batch_size=BATCH_SIZE)
    gone = [obj.pk for obj in existing.values()]
    if gone:
        model.objects.filter(pk__in=gone).delete()
    return {
        "total": len(items),
        "added": len(created),
        "updated": len(changed),
        "deleted": len(gone),
    }


def _snapshot(row):
    return (row.token_url, row.api_base_url, row.username, row.password)


@transaction.atomic
def _store(actor, used, states, cities):
    row = (
        TipaxSettings.objects.select_for_update()
        .filter(pk=SETTINGS_ID)
        .first()
    )
    if row is None or _snapshot(row) != used:
        raise TipaxSettingsChangedError()
    result = {
        "states": _apply(TipaxState, states, STATE_FIELDS),
        "cities": _apply(TipaxCity, cities, CITY_FIELDS),
    }
    row.synced_base_url = row.api_base_url
    row.synced_at = timezone.now()
    row.save(update_fields=["synced_base_url", "synced_at", "updated_at"])
    log_event(
        action=LOCATIONS_SYNCED,
        actor=actor,
        target=row,
        metadata={
            "states_count": len(states),
            "cities_count": len(cities),
        },
    )
    return result


def sync_tipax_locations(*, actor=None, client=None):
    """Read all states and cities from Tipax and replace our cache.

    The settings are read once and compared again inside the
    transaction. If they changed meanwhile nothing is stored. The
    client argument is only for tests.
    """
    row = TipaxSettings.objects.filter(pk=SETTINGS_ID).first()
    if row is None:
        raise TipaxNotConfiguredError()
    used = _snapshot(row)
    if not all(used):
        raise TipaxNotConfiguredError()
    if client is None:
        client = TipaxClient(*used)
    states = _clean_items(client.get_states(), "state", False)
    cities = _clean_items(client.get_cities(), "city", True)
    return _store(actor, used, states, cities)