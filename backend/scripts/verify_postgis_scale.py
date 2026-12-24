#!/usr/bin/env python
"""Phase 7 PostGIS scale gate: 25,000 skewed Yaoundé donors + chunked writes + EXPLAIN ANALYZE."""

from __future__ import annotations

import os
import random
import time
import tracemalloc
from datetime import date, timedelta

import psycopg

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql://metsie_maya:change-me-local-db-password@127.0.0.1:5432/metsie_maya",
)
# Normalize GeoDjango postgis:// scheme for direct psycopg connection.
PG_DSN = DATABASE_URL.replace("postgis://", "postgresql://", 1)

TOTAL_DONORS = 25_000  # 10x–25x MVP pilot donor target (1,000–2,500)
CHUNK_SIZE = 500
BLOOD_GROUPS = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-", "UNKNOWN"]
BLOOD_WEIGHTS = [38, 4, 24, 3, 20, 2, 4, 1, 4]  # skewed toward common groups

# Yaoundé Central Hospital approx coords (lon, lat)
CENTER_LON, CENTER_LAT = 11.5110, 3.8685


def _snap_grid(val: float) -> float:
    return round(round(val / 0.003) * 0.003, 4)


def _generate_donors(count: int, seed: int = 42) -> list[tuple[object, ...]]:
    rng = random.Random(seed)  # noqa: S311 — deterministic synthetic benchmark data only
    today = date.today()
    rows: list[tuple[object, ...]] = []
    for i in range(count):
        # Power-law / skewed spatial distribution: 60% tightly clustered in central hub.
        if rng.random() < 0.60:
            home_lon = _snap_grid(CENTER_LON + rng.gauss(0, 0.025))
            home_lat = _snap_grid(CENTER_LAT + rng.gauss(0, 0.025))
        else:
            home_lon = _snap_grid(CENTER_LON + rng.uniform(-0.22, 0.22))
            home_lat = _snap_grid(CENTER_LAT + rng.uniform(-0.22, 0.22))

        has_work = rng.random() < 0.45
        work_lon = _snap_grid(CENTER_LON + rng.gauss(0, 0.04)) if has_work else None
        work_lat = _snap_grid(CENTER_LAT + rng.gauss(0, 0.04)) if has_work else None

        blood_group = rng.choices(BLOOD_GROUPS, weights=BLOOD_WEIGHTS, k=1)[0]
        is_available = rng.random() < 0.72
        eligible_offset = rng.randint(-120, 60)
        next_eligible_at = today + timedelta(days=eligible_offset)
        daily_alert_count = rng.choices([0, 1, 2], weights=[75, 18, 7], k=1)[0]

        rows.append(
            (
                i + 1,
                "yaounde",
                blood_group,
                is_available,
                next_eligible_at,
                daily_alert_count,
                today,
                f"SRID=4326;POINT({home_lon} {home_lat})",
                f"SRID=4326;POINT({work_lon} {work_lat})" if has_work else None,
            )
        )
    return rows


def main() -> None:
    print(f"Connecting to PostGIS ({PG_DSN.split('@')[-1]})...")
    tracemalloc.start()

    with psycopg.connect(PG_DSN, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute("DROP TABLE IF EXISTS bench_donors;")
            cur.execute(
                """
                CREATE TABLE bench_donors (
                    id BIGINT PRIMARY KEY,
                    city_slug TEXT NOT NULL,
                    blood_group TEXT NOT NULL,
                    is_available BOOLEAN NOT NULL,
                    next_eligible_at DATE NOT NULL,
                    daily_alert_count SMALLINT NOT NULL DEFAULT 0,
                    daily_alert_window_date DATE NOT NULL,
                    location_home GEOGRAPHY(Point, 4326) NOT NULL,
                    location_work GEOGRAPHY(Point, 4326)
                );
                """
            )
            conn.commit()

            t0 = time.perf_counter()
            rows = _generate_donors(TOTAL_DONORS)
            insert_sql = """
                INSERT INTO bench_donors (
                    id, city_slug, blood_group, is_available,
                    next_eligible_at, daily_alert_count, daily_alert_window_date,
                    location_home, location_work
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s,
                    ST_GeogFromText(%s::text),
                    ST_GeogFromText(%s::text)
                );
            """
            inserted = 0
            for start in range(0, TOTAL_DONORS, CHUNK_SIZE):
                chunk = rows[start : start + CHUNK_SIZE]
                cur.executemany(insert_sql, chunk)
                inserted += len(chunk)
            conn.commit()
            insert_s = time.perf_counter() - t0
            _, peak_bytes = tracemalloc.get_traced_memory()
            peak_mib = peak_bytes / 1024 / 1024
            print(
                f"Inserted {inserted} skewed donors in {TOTAL_DONORS // CHUNK_SIZE} chunks "
                f"({CHUNK_SIZE}/chunk) in {insert_s:.2f}s (peak Python mem: {peak_mib:.1f} MiB)"
            )

            # Create partial GiST & composite B-tree indexes from docs/ARCHITECTURE.md
            cur.execute(
                """
                CREATE INDEX idx_bench_donors_home_gist
                  ON bench_donors USING GIST (location_home)
                  WHERE is_available = TRUE AND blood_group <> 'UNKNOWN';
                """
            )
            cur.execute(
                """
                CREATE INDEX idx_bench_donors_work_gist
                  ON bench_donors USING GIST (location_work)
                  WHERE is_available = TRUE
                    AND blood_group <> 'UNKNOWN'
                    AND location_work IS NOT NULL;
                """
            )
            cur.execute(
                """
                CREATE INDEX idx_bench_donors_match_btree
                  ON bench_donors (city_slug, blood_group, next_eligible_at)
                  WHERE is_available = TRUE AND blood_group <> 'UNKNOWN';
                """
            )
            cur.execute("ANALYZE bench_donors;")
            conn.commit()

            origin_wkt = f"SRID=4326;POINT({CENTER_LON} {CENTER_LAT})"
            all_groups = ["AB+", "AB-", "A+", "A-", "B+", "B-", "O+", "O-"]
            waves = [
                ("Wave 1 (5km ISOGROUP O+)", ["O+"], 5_000, 200),
                ("Wave 2 (15km COMPATIBLE O+)", ["O+", "O-"], 15_000, 400),
                ("Wave 3 (30km COMPATIBLE AB+)", all_groups, 30_000, 500),
            ]
            for label, groups, radius_m, limit_n in waves:
                print(f"\n=== EXPLAIN (ANALYZE, BUFFERS) — {label} ===")
                cur.execute(
                    """
                    EXPLAIN (ANALYZE, BUFFERS)
                    SELECT id,
                           LEAST(
                             ST_Distance(location_home, ST_GeogFromText(%s)),
                             COALESCE(ST_Distance(location_work, ST_GeogFromText(%s)), 1e12)
                           ) AS dist_m
                    FROM bench_donors
                    WHERE city_slug = 'yaounde'
                      AND is_available = TRUE
                      AND blood_group = ANY(%s)
                      AND next_eligible_at <= CURRENT_DATE
                      AND (daily_alert_window_date < CURRENT_DATE OR daily_alert_count < 2)
                      AND (
                        ST_DWithin(location_home, ST_GeogFromText(%s), %s)
                        OR (
                          location_work IS NOT NULL
                          AND ST_DWithin(location_work, ST_GeogFromText(%s), %s)
                        )
                      )
                    ORDER BY dist_m ASC
                    LIMIT %s;
                    """,
                    (
                        origin_wkt,
                        origin_wkt,
                        groups,
                        origin_wkt,
                        radius_m,
                        origin_wkt,
                        radius_m,
                        limit_n,
                    ),
                )
                for (line,) in cur.fetchall():
                    print(line)

            cur.execute("DROP TABLE bench_donors;")
            conn.commit()
    print("\nPostGIS benchmark table cleaned up.")


if __name__ == "__main__":
    main()
