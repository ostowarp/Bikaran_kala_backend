from django.urls import path

from .views import (
    CustomerActivateView,
    CustomerDeactivateView,
    CustomerDetailView,
    CustomerListCreateView,
)

urlpatterns = [
    path(
        "stores/<int:pk>/customers/",
        CustomerListCreateView.as_view(),
        name="store-customer-list-create",
    ),
    path(
        "stores/<int:pk>/customers/<int:party_id>/",
        CustomerDetailView.as_view(),
        name="store-customer-detail",
    ),
    path(
        "stores/<int:pk>/customers/<int:party_id>/activate/",
        CustomerActivateView.as_view(),
        name="store-customer-activate",
    ),
    path(
        "stores/<int:pk>/customers/<int:party_id>/deactivate/",
        CustomerDeactivateView.as_view(),
        name="store-customer-deactivate",
    ),
]