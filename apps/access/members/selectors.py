from apps.access.models import StoreMembership



def list_store_members(store):
    return (
        StoreMembership.objects.filter(store=store)
        .select_related("user", "role")
        .order_by("-created_at")
    )



def get_store_member(store, user_id):
    return (
        StoreMembership.objects.filter(store=store, user_id=user_id)
        .select_related("user", "role")
        .first()
    )