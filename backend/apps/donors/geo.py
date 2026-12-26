"""Privacy-preserving coordinate grid snapping and distance-band formatting."""

from __future__ import annotations

from django.contrib.gis.geos import Point

PRIVACY_GRID_STEP_DEG = 0.003  # ~330 m cell width near the equator (Yaoundé)
PRIVACY_GRID_RESOLUTION_M = 330


def snap_coordinate_to_grid(
    lat: float,
    lng: float,
    *,
    step_deg: float = PRIVACY_GRID_STEP_DEG,
) -> tuple[float, float]:
    """Validate and snap (lat, lng) deterministically to the nearest coarse grid cell."""
    if step_deg <= 0:
        raise ValueError("Grid step must be positive.")
    lat_f = float(lat)
    lng_f = float(lng)
    if not (-90.0 <= lat_f <= 90.0):
        raise ValueError("Latitude must be between -90 and 90 degrees.")
    if not (-180.0 <= lng_f <= 180.0):
        raise ValueError("Longitude must be between -180 and 180 degrees.")

    snapped_lat = round(round(lat_f / step_deg) * step_deg, 6)
    snapped_lng = round(round(lng_f / step_deg) * step_deg, 6)
    snapped_lat = max(-90.0, min(90.0, snapped_lat))
    snapped_lng = max(-180.0, min(180.0, snapped_lng))
    return snapped_lat, snapped_lng


def snapped_point(lat: float, lng: float) -> Point:
    """Return a PostGIS SRID=4326 Point snapped to the ~330 m privacy grid."""
    snapped_lat, snapped_lng = snap_coordinate_to_grid(lat, lng)
    return Point(snapped_lng, snapped_lat, srid=4326)


def distance_band_km(distance_meters: float) -> str:
    """Convert raw meter distance into a coarse privacy-preserving band for hospital views."""
    km = max(0.0, float(distance_meters)) / 1000.0
    if km < 2.0:
        return "< 2 km"
    if km < 5.0:
        return "< 5 km"
    if km < 10.0:
        return "< 10 km"
    if km < 15.0:
        return "< 15 km"
    if km < 30.0:
        return "< 30 km"
    return "30+ km"
