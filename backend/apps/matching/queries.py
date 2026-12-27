"""PostGIS UNION ALL candidate query preserving partial GiST index scans at scale."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date

from django.db import connection

# Two independent partial-GiST branches (location_home, location_work) joined via UNION ALL.
# Each branch repeats the exact partial-index predicates (`is_available = TRUE`,
# `blood_group <> 'UNKNOWN'`, `location_* IS NOT NULL`) so PostgreSQL statically proves
# partial GiST index eligibility even when `blood_group = ANY(%s)` is parameterized.
CANDIDATE_QUERY_SQL = """
WITH candidates AS (
    SELECT
        dp.user_id,
        ST_Distance(dp.location_home, ST_GeogFromText(%s::text)) AS dist_m
    FROM donor_profiles dp
    INNER JOIN users u ON u.id = dp.user_id
    WHERE dp.city_id = %s
      AND dp.is_available = TRUE
      AND dp.blood_group <> 'UNKNOWN'
      AND dp.location_home IS NOT NULL
      AND dp.blood_group = ANY(%s)
      AND dp.consented_at IS NOT NULL
      AND (dp.next_eligible_at IS NULL OR dp.next_eligible_at <= %s)
      AND (
          dp.daily_alert_window_date IS NULL
          OR dp.daily_alert_window_date < %s
          OR dp.daily_alert_count < %s
      )
      AND u.is_active = TRUE
      AND u.deleted_at IS NULL
      AND ST_DWithin(dp.location_home, ST_GeogFromText(%s::text), %s)
      AND NOT EXISTS (
          SELECT 1 FROM donation_alerts da
          WHERE da.request_id = %s AND da.donor_id = dp.user_id
      )
      AND NOT EXISTS (
          SELECT 1 FROM donor_pledges p
          WHERE p.request_id = %s
            AND p.donor_id = dp.user_id
            AND p.status IN ('PLEDGED', 'CHECKED_IN', 'DONATED')
      )
    UNION ALL
    SELECT
        dp.user_id,
        ST_Distance(dp.location_work, ST_GeogFromText(%s::text)) AS dist_m
    FROM donor_profiles dp
    INNER JOIN users u ON u.id = dp.user_id
    WHERE dp.city_id = %s
      AND dp.is_available = TRUE
      AND dp.blood_group <> 'UNKNOWN'
      AND dp.location_work IS NOT NULL
      AND dp.blood_group = ANY(%s)
      AND dp.consented_at IS NOT NULL
      AND (dp.next_eligible_at IS NULL OR dp.next_eligible_at <= %s)
      AND (
          dp.daily_alert_window_date IS NULL
          OR dp.daily_alert_window_date < %s
          OR dp.daily_alert_count < %s
      )
      AND u.is_active = TRUE
      AND u.deleted_at IS NULL
      AND ST_DWithin(dp.location_work, ST_GeogFromText(%s::text), %s)
      AND NOT EXISTS (
          SELECT 1 FROM donation_alerts da
          WHERE da.request_id = %s AND da.donor_id = dp.user_id
      )
      AND NOT EXISTS (
          SELECT 1 FROM donor_pledges p
          WHERE p.request_id = %s
            AND p.donor_id = dp.user_id
            AND p.status IN ('PLEDGED', 'CHECKED_IN', 'DONATED')
      )
)
SELECT user_id, MIN(dist_m) AS min_dist_m
FROM candidates
GROUP BY user_id
ORDER BY min_dist_m ASC, user_id ASC
LIMIT %s;
"""


@dataclass(frozen=True)
class CandidateMatch:
    user_id: uuid.UUID
    distance_meters: float


def build_candidate_query_params(
    *,
    request_id: uuid.UUID,
    city_id: uuid.UUID,
    hospital_point,
    blood_groups: tuple[str, ...] | list[str],
    radius_km: int,
    today: date,
    daily_alert_cap: int,
    limit: int,
) -> list[object]:
    """Build ordered SQL bind parameters for `CANDIDATE_QUERY_SQL`."""
    origin_wkt = f"SRID=4326;POINT({hospital_point.x} {hospital_point.y})"
    radius_m = float(radius_km) * 1000.0
    groups_list = list(blood_groups)
    req_id_str = str(request_id)
    city_id_str = str(city_id)

    branch_params: list[object] = [
        origin_wkt,
        city_id_str,
        groups_list,
        today,
        today,
        int(daily_alert_cap),
        origin_wkt,
        radius_m,
        req_id_str,
        req_id_str,
    ]
    return [*branch_params, *branch_params, max(1, int(limit))]


def find_wave_candidates(
    *,
    request_id: uuid.UUID,
    city_id: uuid.UUID,
    hospital_point,
    blood_groups: tuple[str, ...] | list[str],
    radius_km: int,
    today: date,
    daily_alert_cap: int,
    limit: int,
) -> list[CandidateMatch]:
    """Query eligible nearest-first donor candidates purely inside PostgreSQL/PostGIS."""
    params = build_candidate_query_params(
        request_id=request_id,
        city_id=city_id,
        hospital_point=hospital_point,
        blood_groups=blood_groups,
        radius_km=radius_km,
        today=today,
        daily_alert_cap=daily_alert_cap,
        limit=limit,
    )
    with connection.cursor() as cursor:
        cursor.execute(CANDIDATE_QUERY_SQL, params)
        rows = cursor.fetchall()
    return [
        CandidateMatch(
            user_id=row[0] if isinstance(row[0], uuid.UUID) else uuid.UUID(str(row[0])),
            distance_meters=float(row[1]),
        )
        for row in rows
    ]
