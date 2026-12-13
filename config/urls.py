from django.contrib import admin
from django.conf import settings
from django.conf.urls.static import static
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

urlpatterns = [
    path('admin/', admin.site.urls),
    path("api/v1/", include("apps.accounts.urls")),
    path("api/v1/", include("apps.sellers.urls")),
    path("api/v1/", include("apps.stores.urls")),
    path("api/v1/", include("apps.access.urls")),
    path("api/v1/", include("apps.invitations.urls")),
    path("api/v1/", include("apps.access.audit.urls")),
    path("api/v1/", include("apps.catalog.urls")),
    path("api/v1/", include("apps.discounts.urls")),
    path("api/v1/", include("apps.pricing.urls")),
    path("api/v1/", include("apps.inventory.urls")),
    path("api/v1/", include("apps.invoices.urls")),
    path("api/v1/", include("apps.parties.urls")),
]


if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)