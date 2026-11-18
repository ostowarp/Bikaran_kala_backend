from django.urls import path

from .views import SellerMeView, SellerRegisterView

urlpatterns = [
    path("sellers/register/", SellerRegisterView.as_view(), name="seller-register"),
    path("sellers/me/", SellerMeView.as_view(), name="seller-me"),
]