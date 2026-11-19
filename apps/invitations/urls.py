from django.urls import path

from .views import (
    StoreInvitationCancelView,
    StoreInvitationListView,
    StoreInvitationRenewView,
)
from .views_accept import (
    AcceptInvitationView,
    AcceptNewUserInvitationView,
    InvitationPreviewView,
)

urlpatterns = [
    path(
        "stores/<int:store_id>/invitations/",
        StoreInvitationListView.as_view(),
        name="store-invitations",
    ),
    path(
        "stores/<int:store_id>/invitations/<int:invitation_id>/cancel/",
        StoreInvitationCancelView.as_view(),
        name="store-invitation-cancel",
    ),
    path(
        "stores/<int:store_id>/invitations/<int:invitation_id>/renew/",
        StoreInvitationRenewView.as_view(),
        name="store-invitation-renew",
    ),
    path(
        "invitations/preview/",
        InvitationPreviewView.as_view(),
        name="invitation-preview",
    ),
    path(
        "invitations/accept/",
        AcceptInvitationView.as_view(),
        name="invitation-accept",
    ),
    path(
        "invitations/accept-new/",
        AcceptNewUserInvitationView.as_view(),
        name="invitation-accept-new",
    ),
]