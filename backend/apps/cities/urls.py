"""URL patterns for public city/hospital reference endpoints and admin management."""

from django.urls import path

from apps.cities.views import (
    AdminCityDetailView,
    AdminCityListCreateView,
    AdminHospitalListCreateView,
    AdminHospitalSuspendView,
    AdminHospitalVerifyView,
    AdminSummaryView,
    PublicCityHospitalListView,
    PublicCityListView,
)

cities_public_urlpatterns = [
    path("", PublicCityListView.as_view(), name="cities-list"),
    path(
        "<slug:slug>/hospitals/", PublicCityHospitalListView.as_view(), name="city-hospitals-list"
    ),
]

cities_admin_urlpatterns = [
    path("summary/", AdminSummaryView.as_view(), name="admin-summary"),
    path("cities/", AdminCityListCreateView.as_view(), name="admin-cities-list"),
    path("cities/<uuid:pk>/", AdminCityDetailView.as_view(), name="admin-city-detail"),
    path("hospitals/", AdminHospitalListCreateView.as_view(), name="admin-hospitals-list"),
    path(
        "hospitals/<uuid:pk>/verify/",
        AdminHospitalVerifyView.as_view(),
        name="admin-hospital-verify",
    ),
    path(
        "hospitals/<uuid:pk>/suspend/",
        AdminHospitalSuspendView.as_view(),
        name="admin-hospital-suspend",
    ),
]
