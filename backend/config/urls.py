"""Root URL configuration for Metsié-Maya."""

from django.conf import settings
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from apps.accounts.urls import admin_urlpatterns, auth_urlpatterns
from apps.cities.urls import cities_admin_urlpatterns, cities_public_urlpatterns
from apps.core.views import api_status_view, health_live_view, health_ready_view, metrics_view
from apps.donors.urls import donor_urlpatterns
from apps.matching.urls import donor_alert_urlpatterns
from apps.notifications.urls import donor_push_urlpatterns
from apps.requests.urls import (
    donor_request_urlpatterns,
    family_urlpatterns,
    hospital_urlpatterns,
)

urlpatterns = [
    path("health/live", health_live_view, name="health-live"),
    path("health/ready", health_ready_view, name="health-ready"),
    path("metrics", metrics_view, name="metrics"),
    path("api/v1/status/", api_status_view, name="api-status"),
    path("api/v1/auth/", include(auth_urlpatterns)),
    path("api/v1/family/", include(family_urlpatterns)),
    path("api/v1/donor/", include(donor_urlpatterns)),
    path("api/v1/donor/", include(donor_request_urlpatterns)),
    path("api/v1/donor/", include(donor_alert_urlpatterns)),
    path("api/v1/donor/", include(donor_push_urlpatterns)),
    path("api/v1/hospital/", include(hospital_urlpatterns)),
    path("api/v1/cities/", include(cities_public_urlpatterns)),
    path("api/v1/admin/", include(admin_urlpatterns)),
    path("api/v1/admin/", include(cities_admin_urlpatterns)),
    path("admin/", admin.site.urls),
]

if settings.ENABLE_API_DOCS:
    urlpatterns += [
        path("api/v1/schema/", SpectacularAPIView.as_view(), name="openapi-schema"),
        path(
            "api/v1/docs/",
            SpectacularSwaggerView.as_view(url_name="openapi-schema"),
            name="openapi-docs",
        ),
    ]
