from apps.access.models import StoreMembership



def list_store_members(store):
    return (
        StoreMembership.objects.filter(store=store)
        .select_related("user", "role")
        .order_by("-created_at")
    )
