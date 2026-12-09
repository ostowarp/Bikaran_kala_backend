"""Permission codes already registered for party APIs."""

from rest_framework.exceptions import PermissionDenied

from apps.access.checks import has_store_permission

ROLE_PERMISSIONS = {
    "customer": {
        "view": "customers.customer.view",
        "create": "customers.customer.create",
        "update": "customers.customer.update",
    },
    "supplier": {
        "view": "suppliers.supplier.view",
        "create": "suppliers.supplier.create",
        "update": "suppliers.supplier.update",
    },
}


def permission_code(role, action):
    return ROLE_PERMISSIONS[role][action]


def require_role_permission(user, store, role, action):
    code = permission_code(role, action)
    if not has_store_permission(user, store, code):
        raise PermissionDenied("شما مجوز انجام این کار را ندارید.")