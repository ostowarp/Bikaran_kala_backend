from apps.parties.models import Party


def make_party(store, name="Ali", kind="person", **extra):
    return Party.objects.create(store=store, name=name, kind=kind, **extra)