from django.urls import path

from .store_discounts import views

urlpatterns = [
    path(
        "stores/<int:store_id>/discounts/",
        views.DiscountListCreateView.as_view(),
        name="store-discount-list",
    ),
    path(
        "stores/<int:store_id>/discounts/<int:discount_id>/",
        views.DiscountDetailView.as_view(),
        name="store-discount-detail",
    ),
]