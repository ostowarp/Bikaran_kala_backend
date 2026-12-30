from django.urls import path

from .store_discounts import views
from .platform_discounts import views as platform_views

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
    path(
        "admin/discounts/",
        platform_views.PlatformDiscountListCreateView.as_view(),
        name="platform-discount-list",
    ),
    path(
        "admin/discounts/<int:discount_id>/",
        platform_views.PlatformDiscountDetailView.as_view(),
        name="platform-discount-detail",
    ),
]