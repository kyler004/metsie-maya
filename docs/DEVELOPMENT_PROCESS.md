# Metsié-Maya — Engineering & Development Process

This document records the complete end-to-end engineering process used to design, scaffold, harden, implement, and verify **Metsié-Maya**—a bilingual (`fr`/`en`) blood donor network for Cameroon (pilot city: **Yaoundé**, `Africa/Douala`)—from repository creation through **MVP v1 completion (all 7/7 feature slices, PRs `#1`–`#10` merged on `main`)**.

> [!NOTE]
> For system architecture, database schemas, ABO/Rh compatibility rules, and API contracts, see [`docs/ARCHITECTURE.md`](ARCHITECTURE.md). For branch strategy and the complete merged PR ledger, see [`docs/BRANCHING.md`](BRANCHING.md).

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
    H --> I["PR #8: feat/matching-wave-engine"]
    I --> J["PR #9: feat/notifications-adapters"]
    J --> K["PR #10: feat/frontend-pwa-surfaces"]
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

## 4. Complete Slice-by-Slice Implementation Log (`#1`–`#10`)

| PR | Branch | State / Merge SHA | Merged (UTC) | Scope Delivered | Key Verification |
| --- | --- | --- | --- | --- | --- |
| **#1** | `docs/architecture` | MERGED (`3aca624`) | 2026-12-24 | `docs/ARCHITECTURE.md`, `README.md` | Spec review & Mermaid validation |
| **#2** | `chore/repo-scaffold` | MERGED (`1d56db1`) | 2026-12-24 | Monorepo scaffold, CI, Docker Compose, Django/React base | `eslint`, `tsc`, `vitest` 2/2, `vite build`, Docker builds |
| **#3** | `chore/scalability-hardening` | MERGED (`10428c1`) | 2026-12-24 | DB timeouts, `413` guard, metrics, `iter_chunks`, scale compose, 25k benchmark, polling hooks | `audit_scalability.py`, `vitest` 4/4, live LB smoke test, 25k PostGIS benchmark |
| **#4** | `feat/core-security-auth` | MERGED (`e3130f7`) | 2026-12-24 | AES-256-GCM + blind indexes, `PostgresRateLimiter`, append-only `AuditLog` + DB trigger, TTL purge, SMS seam, OTP/JWT/Argon2id/15s-grace rotating refresh/TOTP MFA | **40/40 pytest**, OpenAPI 3.1 (0 warnings) |
| **#5** | `feat/cities-hospitals` | MERGED (`26a730b`) | 2026-12-26 | PostGIS `City` & `Hospital`, `User.hospital` FK promotion (`cities.0001` → `accounts.0002`), `IsVerifiedHospitalStaff`, public & admin APIs, `seed_yaounde` | **47/47 pytest**, OpenAPI 3.1 (0 warnings), `EXPLAIN` `0.198 ms` |
| **#6** | `feat/donors-privacy` | MERGED (`0014def`) | 2026-12-26 | `0.003°` (`~330 m`) coordinate snapping, `DonorProfile` + `RunSQL` partial GiST indexes, `donor_erasing` / `donor_export_collect` signals, export & self-erasure endpoints, `--synthetic-donors` | **56/56 pytest**, OpenAPI 3.1 (0 warnings), `idx_donor_home_gist` `Index Scan` |
| **#7** | `feat/requests-family-flow` | MERGED (`bcac916`) | 2026-12-27 | Encrypted `IdempotencyRecord` + TTL purge, Crockford Base32 check-in PIN/QR, `BloodRequest` / `DonorPledge` / `Donation`, family OTP + opaque 256-bit tracker, hospital approval queue/direct create/extend/fulfill/close, `2×` pledge buffer auto-pause & auto-reopen, one-time check-in + `HOSPITAL_VERIFIED` update + site deferral, `docs/DEVELOPMENT_PROCESS.md` | **61/61 pytest**, OpenAPI 3.1 (**0 warnings**), `EXPLAIN` `0.035 ms` / `0.021 ms`, API Docker build OK |
| **#8** | `feat/matching-wave-engine` | MERGED (`e2f0009`) | 2026-12-27 | `AlertWave` & `DonationAlert` (`matching.0001`), ABO/Rh compatibility matrix, `CANDIDATE_QUERY_SQL` PostGIS `UNION ALL` matcher, chunked `psycopg.sql.SQL` inserts, daily-cap rollover, Procrastinate wave/cancellation/5-min reaper tasks w/ savepoint-safe coalescing, donor alert inbox/accept/decline | **67/67 pytest**, OpenAPI 3.1 (**0 warnings**), `EXPLAIN` `10.106 ms` (dual GiST) / `21.262 ms` (B-tree), API Docker build OK |
| **#9** | `feat/notifications-adapters` | MERGED (`13aee9f`) | 2026-12-29 | `pywebpush 2.3.0` + `httpx 0.29.0`, encrypted `PushSubscription` (`notifications.0001`), jittered retry helper, bilingual GSM-7 SMS templates (`≤ 160 chars`, zero patient PII), `AfricasTalking`/`Twilio`/`OrangeCameroon` adapters, `VapidWebPushProvider` (`404`/`410` auto-prune), Push-first + SMS fallback (`CRITICAL` dual send), chunked Procrastinate tasks | **73/73 pytest**, OpenAPI 3.1 (**0 warnings**), `pg_indexes` clean, API Docker build OK |
| **#10** | `feat/frontend-pwa-surfaces` | MERGED (`3e951d2`) | 2026-12-29 | Exported `frontend/openapi.yml` + 77 generated TS schemas (`src/api/schema.d.ts`), single-flight `401` refresh `apiFetch`, in-memory `AuthContext`, custom Workbox `injectManifest` Web Push SW (`src/sw/sw.ts`), calm medical UI primitives, exact `fr`/`en` i18n parity, all 4 code-split bilingual PWA surfaces, `Surfaces.test.tsx` | `typecheck`, `eslint` (**0 warnings**), **8/8 vitest**, `vite build` + `dist/sw.js`, `audit_scalability.py`, `docker compose build frontend` |

Every time a PR merged to `main`, upstream branches were **rebased cleanly onto `origin/main`** so history stayed linear and conflict-free.

---

## 5. Architecture & Security Invariants Enforced

- **Encryption & Hashing:**
  - AES-256-GCM (`v1:<urlsafe_b64>`) with domain-separated AAD (`users.phone`, `blood_requests.family_phone`, `idempotency:<scope>`, `push_subscriptions.endpoint/p256dh/auth`) and versioned rotation seam (`SecretKeyProvider`).
  - Peppered HMAC-SHA256 blind indexes (`phone_bidx`, `email_bidx`, idempotency keys) and request-scoped check-in PIN digests (`checkin:<request_id>:<CANONICAL_PIN>`).
  - SHA-256 digests for high-entropy opaque tokens (refresh tokens, 256-bit family tracking tokens, push endpoint hashes).
  - Argon2id password hashing for hospital staff and platform admins.
- **Audit Immutability & Privacy Scrubbing:**
  - `AuditLog` uses plain UUID columns (no FKs that could cascade/SET NULL during donor erasure).
  - PostgreSQL `BEFORE UPDATE OR DELETE` trigger (`core.0002_audit_log_immutability_trigger`) rejects tampering even via raw SQL.
  - `scrub_metadata()` enforces an explicit `ALLOWED_METADATA_KEYS` allowlist **and** rejects forbidden substrings (`phone`, `email`, `otp`, `code`, `token`, `secret`, `password`, `lat`, `lon`, `coord`, `location`, `address`, `hiv`, `hepatitis`, `lab`).
- **Database, Matching & Transaction Hygiene:**
  - Explicit `db_index=False` on every FK covered as the leftmost column of a composite index (`BloodRequest.hospital`, `DonorPledge.request`, `DonorPledge.donor`, `Donation.donor`, `Donation.hospital`, `DonorProfile.city`, `Hospital.city`, `User.hospital`, `PushSubscription.user`, etc.).
  - Partial `UNIQUE` and partial B-tree/GiST indexes (`idx_donor_home_gist`, `idx_donor_work_gist`, `idx_requests_active_next_wave`, `idx_requests_open_expires_at`, `uq_req_tracking_token_hash`, `uq_pledge_active_request_donor`, `idx_waves_running_started`, `idx_alerts_req_cancel_pend`).
  - `CANDIDATE_QUERY_SQL` uses a PostGIS **`UNION ALL`** of independent home and work branches; chunked inserts (`BULK_CHUNK_SIZE=500`) composed safely with `psycopg.sql.SQL`.
  - Consistent lock ordering (`BloodRequest` → `DonorPledge` → `DonorProfile` / `DonationAlert`) with `select_for_update(of=("self",))` when joining nullable FKs.
  - External side effects (SMS OTP dispatch, Web Push/SMS fanout, `request_activated` / `request_closed` / `wave_alerts_created` / `request_cancellations_ready` signals) strictly outside DB transactions via `transaction.on_commit(...)` and savepoint-safe Procrastinate task coalescing (`AlreadyEnqueued`).
  - Denormalized counters (`active_pledge_count`, `completed_donation_count`, `alerts_sent_count`) eliminate live `COUNT(*)` on 10s-polled dashboards.
- **Notification Safety:**
  - Push-first delivery outside DB transactions, automatic `404`/`410` dead subscription pruning, automatic SMS fallback, dual Push + SMS on `CRITICAL` urgency when `sms_opt_in=True`.
  - Bilingual GSM 03.38 7-bit SMS templates (`≤ 160 chars`) with zero patient/ward/notes PII.
  - Strict `3s` connect / `8s` read timeouts and jittered exponential retries; secrets/phones/tokens/bodies never logged outside `DEBUG`.
- **API & Frontend Safety:**
  - Keyset/cursor pagination (`DefaultCursorPagination` + specialized cursor classes, max `limit=100`).
  - Consistent `{code, message, details, request_id}` error envelope and OpenAPI 3.1 schema validated with zero warnings (`frontend/openapi.yml` → `frontend/src/api/schema.d.ts`).
  - 24-hour encrypted `Idempotency-Key` support on retry-prone mobile writes (`POST /family/tickets/`, `POST /hospital/requests/`, `POST /hospital/requests/{id}/checkin/`).
  - Access JWT strictly in memory (`AuthContext`), refresh token in `HttpOnly` cookie with single-flight `401` retry; QR codes rendered locally as data URLs (`img-src 'self' data:`); zero lab/diagnosis/deferral-reason UI fields; `Africa/Douala` date/time formatting; exact `fr`/`en` i18n parity.

---

## 6. Real Bugs & Pitfalls Caught and Fixed

Documenting these prevents regressions during post-MVP iteration:

1. **Star-import omission (`dev.py` / `prod.py`):** Python `from .base import *` skips underscore-prefixed helpers (`_env_list`). Renamed to `env_bool`/`env_list`/`parse_database_url` and enforced via `scripts/audit_scalability.py`.
2. **PostGIS `OR` query plan trap (25k benchmark):** Combining `ST_DWithin(location_home, ...)` and `ST_DWithin(location_work, ...)` with `OR` caused PostgreSQL to pick the composite B-tree index with `ST_DWithin` as a post-filter (`rows=1` mis-estimate). Resolved in PR #8 via `CANDIDATE_QUERY_SQL` using `UNION ALL` of two independent GiST-backed branches.
3. **Django 5.2 silently stripping `condition=` on PostGIS `GistIndex`:** `BasePostGISSchemaEditor` drops `WHERE` predicates on `geography` `GistIndex` DDL. Fixed with explicit `RunSQL` in `donors/migrations/0002_partial_gist_indexes.py` and verified against `pg_indexes`.
4. **PostgreSQL `FOR UPDATE` on nullable outer joins:** Chaining `.select_for_update().select_related(...)` on nullable FKs raises `FeatureNotSupported`. Standardized on `select_for_update(of=("self",))`.
5. **DRF `403` instead of `401` on public auth/OTP views:** Views with `authentication_classes = []` omit `WWW-Authenticate`, turning `AuthenticationFailed` into `403`. Added `_AuthPublicAPIView.get_authenticate_header()` returning `"Bearer"`.
6. **Transaction rollback erasing failed OTP attempt counts:** Raising `AuthenticationFailed` inside `transaction.atomic()` rolled back `OtpChallenge.attempts += 1`. Fixed by committing inside the atomic block and raising only after exiting it.
7. **Exception handler masking custom error codes:** `api_exception_handler` used `default_code` instead of `exc.get_codes()`, hiding specific 409 codes (e.g., `hospital_already_verified`). Switched to `exc.get_codes()` when it is a string.
8. **Forbidden substring false positive in audit test:** Key `is_available` triggered substring `"lab"` in test validation; tightened check to underscore-split tokens.
9. **Django `models.E034` index name length (PR #7):** Shortened `idx_req_hosp_status_created`, `idx_pledge_req_checkin_hash`, and `uq_req_tracking_token_hash` to stay `≤ 30` chars.
10. **`IdempotencyRecord.scope` truncation (PR #7):** Widened `max_length` from `64` to `128` for `family_ticket:<64-hex-bidx>` and `hospital_checkin:<hosp-uuid>:<req-uuid>`.
11. **`drf-spectacular` enum collisions (PR #7–#8):** Added explicit `ENUM_NAME_OVERRIDES` entries (`HospitalStatusEnum`, `RequestStatusEnum`, `PledgeStatusEnum`, `RequiredBloodGroupEnum`, `WaveStatusEnum`, `MatchModeEnum`, `AlertChannelEnum`, `DeliveryStatusEnum`, `AlertResponseEnum`) to preserve **0 warnings, 0 errors**.
12. **DRF JSON-only parser `415` in tests (PR #7):** Always pass `format="json"` when posting `{}` to DRF `APIClient` endpoints.
13. **Deferred FK constraint check in pytest:** Django Postgres FKs are `INITIALLY DEFERRED`; tests verifying DB-level FK integrity call `connection.check_constraints()` inside `transaction.atomic()`.
14. **Shell backtick expansion in `gh pr edit`:** Always supply PR descriptions with single-quoted heredoc `gh pr create --body-file - <<'EOF'`.
15. **GDAL version mismatch (host vs container):** Host Ubuntu 24.04 runs GDAL 3.8.4 (`gis.W001` expected); Debian Bookworm container ships `libgdal32` (3.6.2).
16. **`ruff S608` on bulk wave alert `INSERT` (PR #8):** Replaced f-string `VALUES` composition with `psycopg.sql.SQL`.
17. **Nested `django_capture_on_commit_callbacks` blocks (PR #8):** Split capture blocks around `fulfill/` and `dispatch_cancellation_alerts` so commit-deferred tasks execute cleanly in tests; fixed `candidate_cap_for_wave(1, 1) == 50`.
18. **`ruff S105` on OAuth2 endpoint constant (PR #9):** Annotated `OrangeCameroonSMSProvider.TOKEN_URL` with `# noqa: S105 — public OAuth2 URL`.
19. **Workbox `injectManifest` requiring literal `self.__WB_MANIFEST` (PR #10):** Aliasing `const sw = self as unknown as SwGlobalScope; precacheAndRoute(sw.__WB_MANIFEST)` broke `workbox-build` manifest injection. Fixed by declaring `Window.__WB_MANIFEST` globally and calling `precacheAndRoute(self.__WB_MANIFEST)` directly.
20. **SW `NavigationRoute` denylist blocking `/admin` SPA route (PR #10):** Removed `/^\/admin\//` from `src/sw/sw.ts` `denylist` so it matches `frontend/nginx.conf` (only `/api/` and `/health/` proxy to Django).
21. **Lazy-loaded route queries in Vitest (PR #10):** Because all four surfaces load via `React.lazy`, integration tests must `await screen.findBy*` on initial render before firing interactions.

---

## 7. Verification Ledgers (Slices 4/7 – 7/7)

### Backend Final State (after PR #9, verified on live PostgreSQL 16 / PostGIS)
- **Formatting & Lint:** `ruff format --check apps config tests` (`105 files already formatted`), `ruff check .` (`All checks passed!`).
- **Static Scalability Audit:** `python3 scripts/audit_scalability.py` (`PASSED: all static Phase 1-6 checks green.`).
- **Django System & Migration Checks:** `manage.py check` (0 errors; only expected `gis.W001`), `makemigrations --check --dry-run` (`No changes detected`), `migrate --noinput` cleanly applied all app migrations (`accounts.0001–0002`, `cities.0001`, `core.0001–0003`, `donors.0001–0002`, `requests.0001`, `matching.0001`, `notifications.0001`) plus Procrastinate `0001–0047`.
- **OpenAPI 3.1 Contract:** `manage.py spectacular --validate` → **0 warnings, 0 errors** (exported to `frontend/openapi.yml`).
- **Automated Test Suite (`pytest -v`):** **73 passed in 9.89s** across all 9 test modules:
  - `test_audit_ratelimit.py` (4)
  - `test_auth_flows.py` (9)
  - `test_cities_hospitals.py` (7)
  - `test_crypto.py` (16)
  - `test_donors_privacy.py` (9)
  - `test_health.py` (11)
  - `test_matching_wave_engine.py` (6)
  - `test_notifications_adapters.py` (6)
  - `test_requests_family_flow.py` (5)
- **Key `EXPLAIN (ANALYZE, BUFFERS)` Benchmarks:**
  - Hospital active request feed (`idx_req_hosp_status_created`): `Index Scan`, **0.035 ms** (`Buffers: shared hit=4`).
  - Check-in PIN hash lookup (`idx_pledge_req_checkin_hash`): `Index Scan`, **0.021 ms** (`Buffers: shared hit=2`).
  - `CANDIDATE_QUERY_SQL` (5,000 donors, default planner): regional `2 km` all 8 blood groups → **10.106 ms** (natively picked `idx_donor_home_gist` + `idx_donor_work_gist`); clustered Yaoundé `15 km` `O+/O-` → **21.262 ms** (natively picked `idx_donor_match_btree`).
- **Container Build:** `docker compose build api` succeeded (`metsie-maya-api:latest`, non-root `appuser`, `uv sync --frozen`).

### Frontend Final State (PR #10, `feat/frontend-pwa-surfaces`)
- **OpenAPI Type Generation:** `npm --prefix frontend run api:generate` generated `frontend/src/api/schema.d.ts` (**77 schemas**).
- **Typecheck & Lint:** `npm --prefix frontend run typecheck` (**0 errors**), `npm --prefix frontend run lint` (**0 errors, 0 warnings**).
- **Automated Test Suite (`vitest --run`):** **4/4 test files, 8/8 tests passed**:
  - `src/__tests__/hooks.test.ts` (2)
  - `src/__tests__/i18n.test.ts` (1) — exact `fr`/`en` key parity
  - `src/__tests__/HomePage.test.tsx` (1)
  - `src/__tests__/Surfaces.test.tsx` (4) — Family OTP→submit→tracker (`Idempotency-Key`), Donor OTP→alert self-check→PIN/QR, Hospital MFA→queue approve→PIN check-in (`Idempotency-Key`), Admin KPIs→hospital verify→debounced audit filter
- **Production Build & Service Worker:** `npm --prefix frontend run build` succeeded with code-split chunks (`FamilyRoutes`, `DonorRoutes`, `HospitalRoutes`, `AdminRoutes`, `QrCodeBox`, `StaffLoginView`) and `frontend/dist/sw.js` (`18,371` bytes, `15` precache entries / `499.52 KiB`).
- **Static Scalability Audit:** `python3 scripts/audit_scalability.py` (`PASSED: all static Phase 1-6 checks green.`).
- **Container Build:** `docker compose build frontend` succeeded (`metsie-maya-frontend:latest`, `npm ci` + `tsc -b && vite build` + unprivileged Nginx image, `dist/sw.js` `15` precache entries / `499.45 KiB`).

---

## 8. Post-MVP Roadmap & Known Dependency Notes

All **7/7 MVP v1 slices** are complete and merged. Potential post-MVP enhancements (explicitly out of scope for v1):

- **Dependency maintenance:** After safe `npm audit fix` (no `--force`), **9 non-forceable advisories** (`4` moderate, `3` high, `2` critical) remain inside dev/build transitive packages (`vitest`, `tinypool`, `@vitest/mocker`, `jsdom`/`parse5`, `i18next`, `workbox-build`/`serialize-javascript`). Upgrading them requires breaking major version bumps and should be handled in a dedicated maintenance PR.
- **Additional notification channels:** WhatsApp Business API adapter behind the existing `notifications` seam.
- **Product extensions:** Scheduled community blood drives, optional camera QR scanning on the hospital check-in desk, live hospital blood-stock inventory, and native mobile wrappers if PWA + Web Push + SMS reach proves insufficient.
- **Scale promotion seams (when volume warrants):** Swap Postgres rate-limit buckets → Redis, Procrastinate → Celery/Redis (if needed), env-var encryption keys → KMS/Vault, and add PgBouncer + `audit_logs` monthly partitioning.

---

## 9. Pre-Pilot Production Launch Checklist (Yaoundé)

- [ ] Confirm data-protection, health-data residency, medical confidentiality, and consent wording with Cameroon legal counsel and partner blood banks.
- [ ] Confirm policy cooldown defaults (`90` / `120` days) and optional `require_isogroup_only` workflows with partner blood banks.
- [ ] Provision KMS/Vault-backed `SecretKeyProvider` replacing env-var keys, plus documented key-rotation runbook.
- [ ] Wire live SMS gateway credentials (Africa's Talking / Orange Cameroun / Twilio) and VAPID keys; verify delivery SLAs and sender ID registration.
- [ ] Lock PostgreSQL behind private network + PgBouncer (`DB_PGBOUNCER_MODE=true`), revoke `UPDATE`/`DELETE` on `audit_logs` from the runtime DB role, configure automated encrypted backups & restore drill.
- [ ] Disable public Swagger/ReDoc in production (`ENABLE_API_DOCS=false`), verify `COOKIE_SECURE=true`, HSTS, CSP, `METRICS_TOKEN`, and rate-limit tuning under realistic peak traffic.
- [ ] Enforce mandatory TOTP MFA enrollment for all `PLATFORM_ADMIN` and verified `HOSPITAL_STAFF` accounts before onboarding real facilities.
- [ ] Replace synthetic Yaoundé fixtures (`seed_yaounde`) with verified pilot hospital records and run a full end-to-end staging drill.
