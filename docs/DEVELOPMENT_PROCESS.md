# Metsié-Maya — Engineering & Development Process

This document records the complete end-to-end engineering process used to design, scaffold, harden, implement, and verify **Metsié-Maya**—a bilingual (`fr`/`en`) blood donor network for Cameroon (pilot city: **Yaoundé**, `Africa/Douala`)—from repository creation through **Slice 4/7 (Requests, Family Tickets, Pledges & Check-In)**.

> [!NOTE]
> For system architecture, database schemas, ABO/Rh compatibility rules, and API contracts, see [`docs/ARCHITECTURE.md`](ARCHITECTURE.md). For branch ordering and roadmap conventions, see [`docs/BRANCHING.md`](BRANCHING.md).

---

## 1. End-to-End Delivery Pipeline

Every change moved through an explicit **spec → slice → verify → PR** discipline with zero direct pushes to `main`.

```mermaid
flowchart LR
    A["Discovery (/grill-me, 5 rounds)"] --> B["PR #1: docs/architecture"]
    B --> C["PR #2: chore/repo-scaffold"]
    C --> D["PR #3: chore/scalability-hardening"]
    D --> E["PR #4: feat/core-security-auth"]
    E --> F["PR #5: feat/cities-hospitals"]
    F --> G["PR #6: feat/donors-privacy"]
    G --> H["PR #7: feat/requests-family-flow"]
    H --> I["Slice 5: feat/matching-wave-engine"]
    I --> J["Slice 6: feat/notifications-adapters"]
    J --> K["Slice 7: feat/frontend-pwa-surfaces"]
```

---

## 2. Discovery & Design Alignment (`/grill-me`)

Before writing application code, five rounds of structured design alignment resolved every product, clinical-boundary, privacy, and operational trade-off:

| Area | Decision | Rationale |
| --- | --- | --- |
| **Mission & Pilot** | Yaoundé, Cameroon (`Africa/Douala`), bilingual `fr`/`en` | Solves urgent local matching while keeping city parameters (radii, cooldowns, caps) configurable for national expansion. |
| **Application Surfaces** | 4 PWA surfaces: Donor, Family ticket/tracker (no full signup), Hospital console (10s polling), dedicated React Admin portal | Keeps friction minimal for stressed families while enforcing strict RBAC and hospital verification gates. |
| **Trust & Moderation** | Families submit phone-verified tickets into a verified hospital's approval queue before broadcast | Prevents spam/false alarms and ensures clinical ownership of unit counts and blood groups. |
| **Health-Data Boundary** | Minimal non-diagnostic data only (blood group, cooldown date, generic `eligible_after`, coarse `~330 m` snapped pin) | Zero HIV/hepatitis/lab results, zero diagnoses, zero deferral-reason text, zero CNI/ID scans stored in the MVP. |
| **Urgency & Pledge Buffer** | `CRITICAL = 6h`, `URGENT = 24h`, `PLANNED = 72h`; default `2×` pledge buffer (`target_pledge_count`); auto-reopen on cancel/deferral | Accounts for travel/screening attrition without over-alerting donors; stops blasting once target pledges are reached. |
| **Wave Expansion** | `5 km` (`ISOGROUP`) → `15 km` (`COMPATIBLE`) → `30 km` (`COMPATIBLE`), city-configurable | Prioritizes exact-match nearby donors first before widening radius and ABO/Rh compatibility. |
| **Stack** | Django 5.2 LTS + DRF + GeoDjango + `drf-spectacular` (OpenAPI 3.1) + Procrastinate + PostgreSQL 16 / PostGIS + React 19 / Vite 6 / TS / Tailwind v4 PWA | Mature spatial querying, transactional Postgres job queue (no extra Redis dependency in MVP), and strongly typed OpenAPI-to-TS contract. |

---

## 3. Repository Setup & Scalability Charter

1. **Repository creation:** Initialized public GitHub repository `kyler004/metsie-maya` with `main` as default branch.
2. **Architecture-first baseline (PR #1):** Authored `docs/ARCHITECTURE.md` covering the ER diagram, state machine, sequence diagram, ABO/Rh compatibility matrix, encryption model, API surface, and verification gates before creating any app code.
3. **Monorepo scaffold (PR #2):** Organized `backend/` (Django 5.2, 7 domain apps: `core`, `cities`, `accounts`, `donors`, `requests`, `matching`, `notifications`, `uv.lock`, non-root Dockerfile), `frontend/` (React 19, Vite 6, Tailwind v4, `i18next`, PWA manifest/Workbox, `package-lock.json`, unprivileged Nginx Dockerfile), `docker-compose.yml` (one-shot `migrate` init job), `Makefile`, `.github/workflows/ci.yml`, and `docs/BRANCHING.md`.
4. **Production scalability hardening (PR #3):** Hardened the baseline against a 1,000+ user / 100× data-volume charter:
   - PostgreSQL guardrails: `connect_timeout=5s`, `statement_timeout=10s`, `lock_timeout=5s`, `idle_in_transaction_session_timeout=15s`, `DB_PGBOUNCER_MODE` toggle.
   - Early `413` body-size enforcement (`MaxBodySizeMiddleware`, aligned 1 MB with Nginx `client_max_body_size 1m`).
   - Structured correlation IDs, request duration histograms, and bearer-gated `GET /metrics`.
   - `apps/core/db.py` (`iter_chunks`), Gunicorn config (`config/gunicorn.conf.py`), `docker-compose.scale.yml` multi-replica stack, static audit script (`scripts/audit_scalability.py`), and `backend/scripts/verify_postgis_scale.py`.
   - Frontend resilience hooks: `useVisibilityPolling` (pauses polling when `document.hidden`) and `useDebouncedValue`.
   - **Live multi-replica smoke test:** 2 API replicas + 2 Procrastinate workers + PostGIS + Nginx load balancer (9/11 request split, `1.2 MB` POST rejected `413`, security headers verified).
   - **25,000-row skewed Yaoundé PostGIS benchmark:** Loaded in `5.43s` (`6.9 MiB` peak Python memory); Wave 1 / Wave 2 / Wave 3 executed in `68.68 / 31.12 / 59.52 ms`.

---

## 4. Slice-by-Slice Implementation Log

| PR | Branch | State / Merge SHA | Merged (UTC) | Scope Delivered | Key Verification |
| --- | --- | --- | --- | --- | --- |
| **#1** | `docs/architecture` | MERGED (`3aca624`) | 2026-12-24 | `docs/ARCHITECTURE.md`, `README.md` | Spec review & Mermaid validation |
| **#2** | `chore/repo-scaffold` | MERGED (`1d56db1`) | 2026-12-24 | Monorepo scaffold, CI, Docker Compose, Django/React base | `eslint`, `tsc`, `vitest` 2/2, `vite build`, Docker builds |
| **#3** | `chore/scalability-hardening` | MERGED (`10428c1`) | 2026-12-24 | DB timeouts, `413` guard, metrics, `iter_chunks`, scale compose, 25k benchmark, polling hooks | `audit_scalability.py`, `vitest` 4/4, live LB smoke test, 25k PostGIS benchmark |
| **#4** | `feat/core-security-auth` | MERGED (`e3130f7`) | 2026-12-24 | AES-256-GCM + blind indexes, `PostgresRateLimiter`, append-only `AuditLog` + DB trigger, TTL purge, SMS seam, OTP/JWT/Argon2id/15s-grace rotating refresh/TOTP MFA | **40/40 pytest**, OpenAPI 3.1 (0 warnings) |
| **#5** | `feat/cities-hospitals` | MERGED (`26a730b`) | 2026-12-26 | PostGIS `City` & `Hospital`, `User.hospital` FK promotion (`cities.0001` → `accounts.0002`), `IsVerifiedHospitalStaff`, public & admin APIs, `seed_yaounde` | **47/47 pytest**, OpenAPI 3.1 (0 warnings), `EXPLAIN` `0.198 ms` |
| **#6** | `feat/donors-privacy` | MERGED (`0014def`) | 2026-12-26 | `0.003°` (`~330 m`) coordinate snapping, `DonorProfile` + `RunSQL` partial GiST indexes, `donor_erasing` / `donor_export_collect` signals, export & self-erasure endpoints, `--synthetic-donors` | **56/56 pytest**, OpenAPI 3.1 (0 warnings), `idx_donor_home_gist` `Index Scan` |
| **#7** | `feat/requests-family-flow` | Open (this PR) | Pending | Encrypted `IdempotencyRecord` + TTL purge, Crockford Base32 check-in PIN/QR, `BloodRequest` / `DonorPledge` / `Donation`, family OTP + opaque 256-bit tracker, hospital approval queue/direct create/extend/fulfill/close, `2×` pledge buffer auto-pause & auto-reopen, one-time check-in + `HOSPITAL_VERIFIED` update + site deferral, `donor_erasing` / `donor_export_collect` receivers | **61/61 pytest**, OpenAPI 3.1 (**0 warnings, 0 errors**), `ruff` + `audit_scalability.py` green, `EXPLAIN` `0.035 ms` / `0.021 ms`, API Docker build OK |

Every time a PR merged to `main`, all remaining feature branches were **rebased cleanly onto `origin/main`** so slices stayed linear and conflict-free.

---

## 5. Architecture & Security Invariants Enforced

- **Encryption & Hashing:**
  - AES-256-GCM (`v1:<urlsafe_b64>`) with domain-separated AAD (`users.phone`, `blood_requests.family_phone`, `idempotency:<scope>`) and versioned rotation seam (`SecretKeyProvider`).
  - Peppered HMAC-SHA256 blind indexes (`phone_bidx`, `email_bidx`, idempotency keys) and request-scoped check-in PIN digests (`checkin:<request_id>:<CANONICAL_PIN>`).
  - SHA-256 digests for high-entropy opaque tokens (refresh tokens, 256-bit family tracking tokens).
  - Argon2id password hashing for hospital staff and platform admins.
- **Audit Immutability & Privacy Scrubbing:**
  - `AuditLog` uses plain UUID columns (no FKs that could cascade/SET NULL during donor erasure).
  - PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`core.0002_audit_log_immutability_trigger`) rejects tampering even via raw SQL.
  - `scrub_metadata()` enforces an explicit `ALLOWED_METADATA_KEYS` allowlist **and** rejects forbidden substrings (`phone`, `email`, `otp`, `code`, `token`, `secret`, `password`, `lat`, `lon`, `coord`, `location`, `address`, `hiv`, `hepatitis`, `lab`).
- **Database & Transaction Hygiene:**
  - Explicit `db_index=False` on every FK covered as the leftmost column of a composite index (`BloodRequest.hospital`, `DonorPledge.request`, `DonorPledge.donor`, `Donation.donor`, `Donation.hospital`, `DonorProfile.city`, `Hospital.city`, `User.hospital`).
  - Partial `UNIQUE` and partial B-tree/GiST indexes to shrink working sets and prevent duplicate active pledges/alerts.
  - Consistent lock ordering (`BloodRequest` → `DonorPledge` → `DonorProfile`) with `select_for_update(of=("self",))` when joining nullable FKs.
  - External side effects (SMS OTP dispatch, `request_activated` / `request_closed` signals) strictly outside DB transactions or deferred via `transaction.on_commit(...)`.
  - Denormalized counters (`active_pledge_count`, `completed_donation_count`, `alerts_sent_count`) eliminate live `COUNT(*)` on 10s-polled dashboards.
- **API Hygiene:**
  - Keyset/cursor pagination (`DefaultCursorPagination` + `DonationDateCursorPagination` / `CitySlugCursorPagination` / `HospitalNameCursorPagination`, max `limit=100`).
  - Consistent `{code, message, details, request_id}` error envelope and OpenAPI 3.1 schema validated with zero warnings.
  - 24-hour encrypted `Idempotency-Key` support on retry-prone mobile writes (`POST /family/tickets/`, `POST /hospital/requests/`, `POST /hospital/requests/{id}/checkin/`).

---

## 6. Real Bugs & Pitfalls Caught and Fixed

Documenting these prevents regressions during Slices 5–7 and future maintenance:

1. **Star-import omission (`dev.py` / `prod.py`):** Python `from .base import *` skips underscore-prefixed helpers (`_env_list`). Renamed to `env_bool`/`env_list`/`parse_database_url` and enforced via `scripts/audit_scalability.py`.
2. **PostGIS `OR` query plan trap (25k benchmark):** Combining `ST_DWithin(location_home, ...)` and `ST_DWithin(location_work, ...)` with `OR` caused PostgreSQL to pick the composite B-tree index with `ST_DWithin` as a post-filter (`rows=1` mis-estimate). Recorded invariant in `docs/ARCHITECTURE.md` §5.5: Slice 5 (`feat/matching-wave-engine`) must use a **`UNION` of two independent GiST-backed branches**.
3. **Django 5.2 silently stripping `condition=` on PostGIS `GistIndex`:** `BasePostGISSchemaEditor` drops `WHERE` predicates on `geography` `GistIndex` DDL. Fixed with explicit `RunSQL` in `donors/migrations/0002_partial_gist_indexes.py` and verified against `pg_indexes`.
4. **PostgreSQL `FOR UPDATE` on nullable outer joins:** Chaining `.select_for_update().select_related(...)` on nullable FKs raises `FeatureNotSupported`. Standardized on `select_for_update(of=("self",))`.
5. **DRF `403` instead of `401` on public auth/OTP views:** Views with `authentication_classes = []` omit `WWW-Authenticate`, turning `AuthenticationFailed` into `403`. Added `_AuthPublicAPIView.get_authenticate_header()` returning `"Bearer"`.
6. **Transaction rollback erasing failed OTP attempt counts:** Raising `AuthenticationFailed` inside `transaction.atomic()` rolled back `OtpChallenge.attempts += 1`. Fixed by committing inside the atomic block and raising only after exiting it.
7. **Exception handler masking custom error codes:** `api_exception_handler` used `default_code` instead of `exc.get_codes()`, hiding specific 409 codes (e.g., `hospital_already_verified`). Switched to `exc.get_codes()` when it is a string.
8. **Forbidden substring false positive in audit test:** Key `is_available` triggered substring `"lab"` in test validation; tightened check to underscore-split tokens.
9. **Django `models.E034` index name length (Slice 4/7):** Shortened `idx_requests_hosp_status_created` (32 chars) → `idx_req_hosp_status_created` (27 chars), `idx_pledge_request_checkin_hash` (31 chars) → `idx_pledge_req_checkin_hash` (27 chars), and `uq_requests_tracking_token_hash` (31 chars) → `uq_req_tracking_token_hash` (26 chars).
10. **`IdempotencyRecord.scope` truncation (Slice 4/7):** Initial `max_length=64` failed PostgreSQL `StringDataRightTruncation` on `family_ticket:<64-hex-bidx>` (78 chars) and `hospital_checkin:<hosp-uuid>:<req-uuid>` (90 chars). Widened to `max_length=128` and regenerated `core.0003_idempotencyrecord`.
11. **`drf-spectacular` enum collisions (Slice 4/7):** Added `ENUM_NAME_OVERRIDES` entries (`HospitalStatusEnum`, `RequestStatusEnum`, `PledgeStatusEnum`, `RequiredBloodGroupEnum`) to restore **0 warnings, 0 errors**.
12. **DRF JSON-only parser `415` in tests (Slice 4/7):** Explicit `format="json"` required when posting `{}` to endpoints when `JSONParser` is the sole DRF parser.
13. **Deferred FK constraint check in pytest:** Django Postgres FKs are `INITIALLY DEFERRED`; tests checking DB-level FK integrity call `connection.check_constraints()` inside `transaction.atomic()`.
14. **Shell backtick expansion in `gh pr edit`:** Always supply PR descriptions with single-quoted heredoc `gh pr create --body-file - <<'EOF'`.
15. **GDAL version mismatch (host vs container):** Host Ubuntu 24.04 runs GDAL 3.8.4 (`gis.W001` expected); Debian Bookworm container ships `libgdal32` (3.6.2).

---

## 7. Slice 4/7 (`feat/requests-family-flow`) Verification Ledger

Verified against a fresh live PostgreSQL 16 / PostGIS container (`metsie-maya-db-1`) before cleanup (`docker compose down -v`):

- **Formatting & Lint:** `ruff format --check apps config tests` (`83 files already formatted`), `ruff check .` (`All checks passed!`).
- **Static Scalability Audit:** `python3 scripts/audit_scalability.py` (`PASSED: all static Phase 1-6 checks green.`).
- **Django System & Migration Checks:** `manage.py check` (0 errors; only expected `gis.W001`), `makemigrations --check --dry-run` (`No changes detected`), `migrate --noinput` cleanly applied `core.0003_idempotencyrecord`, `requests.0001_initial`, and Procrastinate `0001`–`0047`.
- **OpenAPI 3.1 Contract:** `manage.py spectacular --validate --file /tmp/openapi.yml` (**0 warnings, 0 errors**).
- **Automated Test Suite:** `pytest -v` → **61 passed in 5.36s** across:
  - `test_audit_ratelimit.py` (4) — including `idempotency_records` TTL purge
  - `test_auth_flows.py` (9)
  - `test_cities_hospitals.py` (7)
  - `test_donors_privacy.py` (9)
  - `test_requests_family_flow.py` (5) — family OTP/idempotency/tracking, cross-hospital `404` & unverified `403`, desk overrides/reject/extend/fulfill/close + signals, `2×` buffer auto-pause & cancel/deferral auto-reopen, one-time PIN/QR check-in + `HOSPITAL_VERIFIED` update + cooldown enforcement, donor export & erasure integration, live `EXPLAIN`
  - `test_crypto.py` (16)
  - `test_health.py` (11)
- **PostgreSQL Index Audit (`pg_indexes`):** Confirmed all partial `WHERE` predicates (`idx_requests_active_next_wave`, `idx_requests_open_expires_at`, `uq_req_tracking_token_hash`, `uq_pledge_active_request_donor`) and zero duplicate FK indexes.
- **Query Plans (`EXPLAIN (ANALYZE, BUFFERS)`):**
  - Hospital active request feed (`idx_req_hosp_status_created`): `Index Scan`, **0.035 ms** execution (`Buffers: shared hit=4`).
  - Check-in PIN hash lookup (`idx_pledge_req_checkin_hash`): `Index Scan`, **0.021 ms** execution (`Buffers: shared hit=2`).
- **Container Build:** `docker compose build api` succeeded (`metsie-maya-api:latest`, non-root `appuser` uid `10001`, `uv sync --frozen`).

---

## 8. Remaining Work (Slices 5–7)

| Slice | Branch | Scope |
| --- | --- | --- |
| **5/7** | `feat/matching-wave-engine` | ABO/Rh compatibility matrix, `AlertWave` & `DonationAlert` models, PostGIS **`UNION` of two GiST-backed branches** (`location_home` + `location_work`), chunked alert inserts (`ON CONFLICT DO NOTHING`), daily alert cap, Procrastinate wave tasks wired to `request_activated` / `request_closed`, stale-job reaper, request & pledge expiry jobs, cancellation dispatch, donor alert inbox/accept/decline endpoints. |
| **6/7** | `feat/notifications-adapters` | `PushSubscription` encrypted model + endpoints, `pywebpush` VAPID adapter (auto-delete `404`/`410`), bilingual GSM-7 SMS templates (`≤ 160 chars`, zero patient PII), Web Push-first + SMS fallback policy, production SMS gateway interface seams (Africa's Talking / Twilio / Orange Cameroun), retry/timeout hardening. |
| **7/7** | `feat/frontend-pwa-surfaces` | Regenerate TypeScript API client from OpenAPI 3.1 schema, implement all 4 bilingual PWA surfaces (`/donor/*`, `/request` & `/track/:token`, `/hospital/*` with 10s visibility polling + PIN/QR check-in, `/admin/*`), Workbox push service worker, calm medical design tokens, responsive/accessible mobile-first UI, `npm audit` cleanup of dev-dependency advisories, E2E verification. |

---

## 9. Pre-Pilot Production Launch Checklist (Yaoundé)

- [ ] Confirm data-protection, health-data residency, medical confidentiality, and consent wording with Cameroon legal counsel and partner blood banks.
- [ ] Confirm policy cooldown defaults (`90` / `120` days) and optional `require_isogroup_only` workflows with partner blood banks.
- [ ] Provision KMS/Vault-backed `SecretKeyProvider` replacing env-var keys, plus documented key-rotation runbook.
- [ ] Wire live SMS gateway credentials (Africa's Talking / Orange Cameroun / Twilio) and VAPID keys; verify delivery SLAs and sender ID registration.
- [ ] Lock PostgreSQL behind private network + PgBouncer, revoke `UPDATE`/`DELETE` on `audit_logs` from the runtime DB role, configure automated encrypted backups & restore drill.
- [ ] Disable public Swagger/ReDoc in production (`ENABLE_API_DOCS=false`), verify `COOKIE_SECURE=true`, HSTS, CSP, and rate-limit tuning under realistic peak traffic.
- [ ] Enforce mandatory TOTP MFA enrollment for all `PLATFORM_ADMIN` and verified `HOSPITAL_STAFF` accounts before onboarding real facilities.
- [ ] Replace synthetic Yaoundé fixtures (`seed_yaounde`) with verified pilot hospital records and run full end-to-end staging drill.
