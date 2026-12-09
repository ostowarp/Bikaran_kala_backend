from django.urls import path

from .views import CustomerDetailView, CustomerListCreateView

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
]