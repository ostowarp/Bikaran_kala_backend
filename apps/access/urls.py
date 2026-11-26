from django.urls import path

from .views import (
    MyPlatformPermissionsView,
    MyStorePermissionsView,
    PermissionCatalogView,
)
from .roles.views import StoreRoleDetailView, StoreRoleListView
from .members.views import (
    StoreMemberDeactivateView,
    StoreMemberDetailView,
    StoreMemberListView,
)

urlpatterns = [
    path(
        "access/permission-catalog/",
        PermissionCatalogView.as_view(),
        name="permission-catalog",
    ),
    path(
        "access/my-platform-permissions/",
        MyPlatformPermissionsView.as_view(),
        name="my-platform-permissions",
    ),
    path(
        "stores/<int:store_id>/members/",
        StoreMemberListView.as_view(),
        name="store-members",
    ),
    path(
        "stores/<int:store_id>/members/<int:user_id>/",
        StoreMemberDetailView.as_view(),
        name="store-member-detail",
    ),
    path(
        "stores/<int:store_id>/members/<int:user_id>/deactivate/",
        StoreMemberDeactivateView.as_view(),
        name="store-member-deactivate",
    ),
    path(
        "stores/<int:store_id>/roles/",
        StoreRoleListView.as_view(),
        name="store-roles",
    ),
    path(
        "stores/<int:store_id>/roles/<int:role_id>/",
        StoreRoleDetailView.as_view(),
        name="store-role-detail",
    ),
    path(
        "stores/<int:store_id>/my-permissions/",
        MyStorePermissionsView.as_view(),
        name="store-my-permissions",
    ),
]