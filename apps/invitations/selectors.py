"""خواندن داده‌های دعوت‌نامه (بدون تغییر دادن چیزی)."""

from django.db.models import Q

from apps.access.models import Role, Scope

from .models import Invitation


def list_store_invitations(store):
    """دعوت‌های یک فروشگاه، تازه‌ترین اول."""
    return Invitation.objects.filter(store=store).select_related(
        "role", "invited_by"
    )


def get_assignable_role(store, role_id):
    """نقشی که می‌شود در این فروشگاه داد: آماده یا متعلق به همین فروشگاه."""
    return (
        Role.objects.filter(scope=Scope.STORE)
        .filter(Q(store__isnull=True) | Q(store=store))
        .filter(pk=role_id)
        .first()
    )

def get_store_invitation(store, invitation_id):
    """دعوت را فقط در همین فروشگاه پیدا می‌کند (ضد IDOR)."""
    return (
        Invitation.objects.select_related("role", "invited_by")
        .filter(store=store, pk=invitation_id)
        .first()
    )