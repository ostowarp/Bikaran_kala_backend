"""Copy the Tipax states and cities into our cache tables.

It only calls the sync service. Only the counts are printed. The
answer of Tipax and the settings are never printed.
"""

from django.core.management.base import BaseCommand, CommandError

from apps.pricing.shipping.tipax.errors import TipaxError
from apps.pricing.shipping.tipax.locations_services import (
    sync_tipax_locations,
)

KINDS = ("states", "cities")
KEYS = ("total", "added", "updated", "deleted")
LINE = "%s: total=%d added=%d updated=%d deleted=%d"


class Command(BaseCommand):
    help = "Read all Tipax states and cities and replace our cache."

    def handle(self, *args, **options):
        try:
            result = sync_tipax_locations()
        except TipaxError as exc:
            raise CommandError(self.describe(exc)) from exc
        for kind in KINDS:
            values = [result[kind][key] for key in KEYS]
            self.stdout.write(LINE % tuple([kind] + values))

    @staticmethod
    def describe(exc):
        text = "Tipax sync failed [%s]: %s" % (exc.default_code, exc.detail)
        if exc.upstream_status is not None:
            text += " (upstream status %s)" % exc.upstream_status
        return text