# Metsié-Maya — Architecture Specification

**Status:** Implemented — MVP v1 Complete (PRs `#1`–`#10` merged on `main`; pre-pilot operational checklist pending)  
**Pilot Region:** Yaoundé, Cameroon (`Africa/Douala`, UTC+1)  
**Languages:** French (`fr`) and English (`en`) from Day One  
**Core Stack:** Django 5.2 + DRF + GeoDjango · PostgreSQL 16 + PostGIS · Procrastinate · React 19 + Vite 6 + TypeScript + Tailwind v4 PWA · Docker Compose

---

## 1. Product Overview & MVP Scope

**Metsié-Maya** connects verified hospitals and blood banks in Cameroon with compatible, eligible blood donors nearby when urgent blood needs arise. The platform replaces frantic phone-trees and unverified social-media posts with a fast, verified, privacy-preserving dispatch loop.

### 1.1 In Scope (MVP v1)
- **Emergency request & hospital-gated approval loop:**
  - Verified hospitals and blood banks create urgent requests directly.
  - Families submit lightweight, phone-verified tickets tied to a specific verified hospital; tickets stay quarantined in that hospital's approval queue until staff explicitly approve and broadcast them.
- **Privacy-preserving geographic & ABO/Rh matching:**
  - Server-side PostGIS spatial matching (`ST_DWithin`) with expanding radius waves (`5 km → 15 km → 30 km`, configurable per city).
  - Exact ABO/Rh (isogroup) prioritized in Wave 1; medically compatible whole-blood / RBC donors added in subsequent waves.
- **Pluggable alert delivery & fatigue protection:**
  - In-app inbox + Web Push (VAPID) + pluggable SMS gateway adapter (mock/console locally; clean seam for Africa's Talking, Twilio, or Orange SMS in production).
  - Daily per-donor alert cap, 2× pledge buffer (configurable), auto-reopen on cancellation, expiry by urgency, and cancellation notices when requests close.
- **Donor eligibility, cooldown & donation history:**
  - Minimal non-diagnostic health profile, configurable donation cooldown tracking, generic temporary deferral date (`eligible_after`), short one-time check-in code/QR to confirm completed donations, and self-service data export/deletion.
- **Four client surfaces inside one mobile-first bilingual React/Vite PWA:**
  1. **Donor App** (mobile-first)
  2. **Family Request & Tracking Flow** (no full signup required)
  3. **Hospital / Blood Bank Console** (desktop-friendly responsive)
  4. **Dedicated React Admin Portal** (hospital verification, immutable audit-log viewer, city configuration, aggregate platform metrics; Django Admin retained solely for break-glass superuser maintenance)

### 1.2 Explicitly Out of Scope (MVP v1)
- Live hospital blood-stock inventory management.
- Scheduled community blood drives and campaign registration.
- Native iOS / Android store builds (addressed later only if PWA + Web Push + SMS reach proves insufficient).
- Storage or processing of diagnostic lab screening results (HIV, HBV, HCV, syphilis, etc.).
- Unverified public/peer-to-peer emergency broadcasts.
- Automated WhatsApp Business API delivery (planned as an additional adapter behind the same notification interface).

---

## 2. Scale Contract & Reliability Envelope

Metsié-Maya is designed as a **modular monolith** running cleanly on PostgreSQL/PostGIS for MVP simplicity while meeting production multi-replica reliability targets (**1,000+ active donors, 100× MVP data volume, and ≥ 2 stateless replicas per tier**) without architectural rewrites.

| Dimension | MVP Pilot (Yaoundé) | Design Target (100× Scale Envelope) |
| --- | --- | --- |
| Registered donors | 1,000 – 2,500 | 100,000 – 250,000 |
| Verified hospitals / blood banks | 5 – 20 | 500+ across multiple cities |
| Concurrent active web sessions | ~100 | 2,000+ |
| Active blood requests (simultaneous) | 10 – 50 | 1,000+ |
| Historical blood requests | ~1,000 / year | 100,000+ |
| API & Worker replicas | 1 API + 1 Worker (dev) | ≥ 2 Gunicorn/Django API + ≥ 2 Procrastinate Workers behind LB |
| Shared local disk between services | **None** | **None** (ephemeral scratch only) |

### 2.1 Explicit Bounds & Retention Windows
- **HTTP request body cap:** `1 MB` max globally (aligned between reverse proxy `client_max_body_size` and Django `DATA_UPLOAD_MAX_MEMORY_SIZE`); no large binary uploads required in MVP.
- **Pagination:** Every collection endpoint enforces **cursor/keyset pagination** (`default_limit=25`, `max_limit=100`). Unbounded `SELECT` queries are forbidden.
- **Batch sizing:** Matching/alert dispatches process in chunks of **500–1,000 rows** using PostgreSQL `= ANY(%s)` array parameters rather than large `IN (...)` lists.
- **Rate limits (shared PostgreSQL buckets in MVP; Redis-swappable):**
  - OTP request: 3 per 10 min per phone blind index; 10 per 10 min per IP hash.
  - OTP verification: 5 attempts per challenge before invalidation.
  - Family ticket creation: 3 per hour per phone blind index; 10 per hour per IP hash.
  - Staff/admin login: 5 failed attempts per 15 min per account + IP hash.
  - Authenticated polling / read APIs: 60 req/min per session.
- **Retention & TTL cleanup (scheduled Procrastinate maintenance job):**
  - `otp_challenges`: purge 24 hours after expiry/consumption.
  - `refresh_tokens`: purge 30 days after expiry/revocation.
  - `rate_limit_buckets`: purge 24 hours after window end.
  - `push_subscriptions`: delete immediately on `410 Gone` / `404` push responses.
  - `donation_alerts` / `donor_pledges` PII links: retained for active operational window; unlinked or hard-deleted upon donor erasure request.
  - `audit_logs`: append-only hot retention for 24 months (partitioning/archival path to cold object storage once volume warrants).

### 2.2 MVP Simplicity vs. Scale-Up Swap Seams
To minimize moving parts in MVP, **PostgreSQL + PostGIS** is the single stateful store for domain data, spatial queries, background jobs (**Procrastinate**), and rate-limit buckets. Clean adapter boundaries allow zero-rewrite promotion when traffic justifies it:
- `TaskQueue` seam: **Procrastinate** (`SKIP LOCKED` + `LISTEN/NOTIFY`) → **Celery + Redis** when sustained job throughput exceeds Postgres polling comfort.
- `RateLimiter` / `Cache` seam: **PostgreSQL buckets** → **Redis** atomic sliding-window Lua/INCR when write RPS grows.
- `SecretKeyProvider` seam: environment-injected versioned master key → **KMS / Vault** envelope encryption.
- `SMSProvider` seam: `ConsoleSMSProvider` / `InMemorySMSProvider` → `AfricasTalkingSMSProvider` / `TwilioSMSProvider` / `OrangeCameroonSMSProvider`.

### 2.3 Connection Pool Budget & Server-Side Timeouts
PostgreSQL defaults to `max_connections = 100`. Size every tier conservatively so deploys and spikes stay well below the ceiling:
- **Multi-replica target:** `(2 API replicas × 2 Gunicorn workers × 2 threads = 8 max active DB conns) + (2 Procrastinate workers × 2 concurrency + 2 listener conns = 6) = 14 connections` (leaving > 80% headroom for migrations, admin sessions, and horizontal scale-up).
- **PgBouncer readiness:** Set `DB_PGBOUNCER_MODE=true` when introducing transaction pooling (forces `CONN_MAX_AGE=0` and `DISABLE_SERVER_SIDE_CURSORS=True`; never rely on session-level advisory locks on HTTP paths).
- **Server-side guardrails (configured in `config/settings/base.py`):** `connect_timeout=5s`, `statement_timeout=10s`, `lock_timeout=5s`, and `idle_in_transaction_session_timeout=15s`.
- **Observability:** Gunicorn recycles workers (`max_requests=1000`, jitter `100`). Prometheus-format metrics are exposed at `GET /metrics` (guarded by `METRICS_TOKEN` bearer auth outside `DEBUG=True`) with bounded route-pattern labels.

---

## 3. System Architecture

```mermaid
flowchart LR
    subgraph Clients["Clients (Bilingual FR/EN PWA)"]
        Donor["Donor App"]
        Family["Family Ticket & Tracker"]
        Hospital["Hospital Console"]
        Admin["React Admin Portal"]
    end

    Proxy["Reverse Proxy / Load Balancer\n(TLS, CSP/HSTS, Gzip, 1MB Limit)"]

    subgraph API["Stateless API Tier (>= 2 replicas)"]
        API1["Django + DRF + GeoDjango\n(Gunicorn Replica 1)"]
        API2["Django + DRF + GeoDjango\n(Gunicorn Replica 2)"]
    end

    subgraph Data["Shared State (PostgreSQL + PostGIS)"]
        PG[("PostgreSQL 16 + PostGIS\n(Domain, GiST Spatial Index,\nAudit Log, Rate Limits, Procrastinate)")]
    end

    subgraph Workers["Stateless Worker Tier (>= 2 replicas)"]
        W1["Procrastinate Worker 1\n(Waves, Alerts, Expiry, Reaper)"]
        W2["Procrastinate Worker 2\n(Waves, Alerts, Expiry, Reaper)"]
    end

    subgraph External["External Gateways (Pluggable Adapters)"]
        Push["Web Push Service (VAPID)"]
        SMS["SMS Provider\n(Mock / Africa's Talking / Twilio / Orange)"]
    end

    Donor --> Proxy
    Family --> Proxy
    Hospital --> Proxy
    Admin --> Proxy

    Proxy --> API1
    Proxy --> API2

    API1 --> PG
    API2 --> PG

    W1 --> PG
    W2 --> PG

    W1 --> Push
    W1 --> SMS
    W2 --> Push
    W2 --> SMS
```

---

## 4. Domain Model & Database Schema (GeoDjango / PostGIS)

```mermaid
erDiagram
    cities ||--o{ hospitals : contains
    cities ||--o{ blood_requests : scopes
    users ||--o| donor_profiles : owns
    hospitals ||--o{ users : employs
    hospitals ||--o{ blood_requests : owns
    blood_requests ||--o{ alert_waves : schedules
    alert_waves ||--o{ donation_alerts : dispatches
    blood_requests ||--o{ donation_alerts : tracks
    donor_profiles ||--o{ donation_alerts : receives
    blood_requests ||--o{ donor_pledges : collects
    donor_profiles ||--o{ donor_pledges : submits
    blood_requests ||--o{ donations : fulfills
    hospitals ||--o{ donations : records
    donor_profiles ||--o{ donations : history
    users ||--o{ push_subscriptions : registers
    users ||--o{ refresh_tokens : holds
    users ||--o{ audit_logs : performs
```

### 4.1 Core Tables & Key Constraints

| Table | Purpose & Key Columns | Critical Indexes & Constraints |
| --- | --- | --- |
| `cities` | Pilot & rollout configuration: `id` (UUID), `slug` (`yaounde`), `name_fr`, `name_en`, `timezone` (`Africa/Douala`), `center_point` (`PointField`, geography), `wave_radii_km` (`[5, 15, 30]`), `wave_interval_minutes` (`12`), `default_pledge_multiplier` (`2`), `cooldown_male_days` (`90`), `cooldown_female_days` (`120`), `cooldown_unspecified_days` (`120`), `daily_alert_cap` (`2`), `is_active`. | `UNIQUE(slug)`. Note: cooldown defaults are policy-configurable and must be confirmed with partner blood banks before clinical launch. |
| `users` | Custom Django user: `id` (UUID), `role` (`DONOR`, `HOSPITAL_STAFF`, `PLATFORM_ADMIN`), `hospital_id` (FK nullable; required for `HOSPITAL_STAFF`), `display_name` (first name / alias for donors), `phone_enc` (AES-256-GCM nullable), `phone_bidx` (HMAC-SHA256 nullable), `email_enc` (nullable), `email_bidx` (nullable), `password` (Argon2id; staff/admin only), `preferred_locale` (`fr`/`en`), `mfa_enabled`, `totp_secret_enc` (nullable), `is_active`, `deleted_at`. | Partial `UNIQUE(phone_bidx) WHERE phone_bidx IS NOT NULL`; partial `UNIQUE(email_bidx) WHERE email_bidx IS NOT NULL`; B-tree `(hospital_id, role)`. |
| `hospitals` | Medical facilities & blood banks: `id` (UUID), `city_id`, `name`, `facility_type` (`HOSPITAL`, `BLOOD_BANK`, `CLINIC`), `status` (`PENDING`, `VERIFIED`, `SUSPENDED`), `address_text`, `public_phone`, `license_reference`, `location` (`PointField(geography=True, srid=4326)`), `verified_by_id`, `verified_at`, `created_at`. | **GiST** index on `location`; B-tree `(city_id, status)`. Publicly queryable only when `status = 'VERIFIED'`. |
| `donor_profiles` | Minimal non-diagnostic profile: `user_id` (PK/FK), `city_id`, `blood_group` (`A+`, `A-`, `B+`, `B-`, `AB+`, `AB-`, `O+`, `O-`, `UNKNOWN`), `blood_group_status` (`SELF_DECLARED`, `HOSPITAL_VERIFIED`), `sex_for_cooldown` (`MALE`, `FEMALE`, `UNSPECIFIED`), `custom_cooldown_days` (nullable override ≥ policy minimum), `last_donation_at` (date nullable), `next_eligible_at` (date computed on write from cooldown + deferral), `eligible_after` (generic temporary deferral date; **no medical reason stored**), `is_available` (bool), `location_home` (`PointField(geography=True, srid=4326)`, snapped to ~250–500 m grid), `location_work` (nullable snapped `PointField`), `location_updated_at`, `daily_alert_count`, `daily_alert_window_date`, `last_alerted_at`, `push_opt_in`, `sms_opt_in`, `consent_version`, `consented_at`. | **Partial GiST** on `location_home WHERE is_available = TRUE AND blood_group <> 'UNKNOWN'`; **partial GiST** on `location_work WHERE is_available = TRUE AND blood_group <> 'UNKNOWN' AND location_work IS NOT NULL`; composite B-tree `(city_id, blood_group, next_eligible_at)` for fast candidate filtering. **Zero lab/disease fields permitted.** |
| `blood_requests` | Urgent hospital & family-originated requests: `id` (UUID), `city_id`, `hospital_id`, `source` (`HOSPITAL`, `FAMILY`), `status`, `urgency` (`CRITICAL`, `URGENT`, `PLANNED`), `blood_group_needed` (enum, excl. `UNKNOWN`), `units_needed` (`SmallInteger >= 1`), `target_pledge_count` (default `2 * units_needed`), `ward_bed_ref` (short non-sensitive text), `notes_public` (max 280 chars, sanitized), `family_phone_enc`, `family_phone_bidx`, `tracking_token_hash` (SHA-256 of 256-bit opaque token), `approved_by_staff_id`, `approved_at`, `rejection_reason`, `current_wave_number`, `current_radius_km`, `next_wave_at`, `expires_at`, `closed_at`, **denormalized counters**: `active_pledge_count`, `completed_donation_count`, `alerts_sent_count`, `created_at`, `updated_at`. | B-tree `(hospital_id, status, created_at DESC)`; partial B-tree `(next_wave_at) WHERE status = 'ACTIVE'`; partial B-tree `(expires_at) WHERE status IN ('ACTIVE', 'PAUSED_TARGET_MET', 'PENDING_HOSPITAL_APPROVAL')`; partial `UNIQUE(tracking_token_hash) WHERE tracking_token_hash IS NOT NULL`. Counters updated transactionally on writes so polled dashboards never execute live `COUNT(*)`. |
| `alert_waves` | Execution record per wave: `id` (UUID), `request_id`, `wave_number`, `radius_km`, `match_mode` (`ISOGROUP`, `COMPATIBLE`), `status` (`QUEUED`, `RUNNING`, `COMPLETED`, `SKIPPED`, `FAILED`), `matched_count`, `dispatched_count`, `started_at`, `finished_at`, `error_summary`. | `UNIQUE(request_id, wave_number)`. |
| `donation_alerts` | One alert record per donor per request: `id` (UUID), `request_id`, `wave_id`, `donor_id`, `primary_channel` (`IN_APP`, `PUSH`, `SMS`), `push_status`, `sms_status`, `sent_at`, `read_at`, `responded_at`, `cancellation_sent_at`. | `UNIQUE(request_id, donor_id)` (prevents duplicate alerts across waves); B-tree `(donor_id, sent_at DESC)` for alert inbox keyset pagination. |
| `donor_pledges` | Donor pledge & check-in state: `id` (UUID), `request_id`, `donor_id`, `status` (`PLEDGED`, `CHECKED_IN`, `DONATED`, `CANCELLED`, `EXPIRED`, `DEFERRED_AT_SITE`), `checkin_code_hash` (HMAC of short 8-char Crockford Base32 PIN / QR payload), `checkin_expires_at`, `self_check_confirmed_at`, `checked_in_by_staff_id`, `completed_at`, `created_at`. | Partial `UNIQUE(request_id, donor_id) WHERE status IN ('PLEDGED', 'CHECKED_IN', 'DONATED')`; B-tree `(request_id, checkin_code_hash)` for fast check-in lookup; B-tree `(donor_id, created_at DESC)`. |
| `donations` | Immutable record of completed donations: `id` (UUID), `donor_id` (FK `SET NULL` on donor erasure), `hospital_id`, `request_id` (nullable), `blood_group_at_donation`, `donated_at`, `verified_by_staff_id`, `created_at`. | B-tree `(donor_id, donated_at DESC)`; B-tree `(hospital_id, donated_at DESC)`. |
| `push_subscriptions` | Encrypted Web Push endpoints: `id`, `user_id`, `endpoint_hash` (SHA-256), `endpoint_enc`, `p256dh_enc`, `auth_enc`, `user_agent_short`, `created_at`. | `UNIQUE(endpoint_hash)`; B-tree `(user_id)`. |
| `otp_challenges` | Short-lived OTP challenges: `id`, `phone_bidx`, `purpose` (`DONOR_LOGIN`, `FAMILY_TICKET`), `code_hash` (HMAC), `attempts`, `max_attempts` (`5`), `expires_at`, `consumed_at`, `created_at`. | B-tree `(phone_bidx, purpose, expires_at DESC)`; B-tree `(expires_at)` for TTL purge. |
| `refresh_tokens` | Multi-tab safe refresh rotation: `id`, `user_id`, `family_id`, `token_hash` (SHA-256), `expires_at`, `rotated_at`, `replaced_by_id`, `revoked_at`, `created_at`. | `UNIQUE(token_hash)`; B-tree `(family_id)`; B-tree `(expires_at)` for TTL purge. |
| `rate_limit_buckets` | Shared Postgres rate-limit state (MVP): `bucket_key`, `window_start`, `count`, `expires_at`. | PK `(bucket_key, window_start)`; B-tree `(expires_at)` for TTL purge. |
| `audit_logs` | Immutable append-only audit log: `id` (BigSerial), `actor_id` (nullable UUID), `actor_role`, `hospital_id` (nullable), `action`, `target_type`, `target_id`, `metadata_json` (scrubbed of phone/email/coords/health data), `ip_hash`, `correlation_id`, `created_at`. | B-tree `(created_at DESC)`; B-tree `(hospital_id, created_at DESC)`; B-tree `(action, created_at DESC)`. DB role/trigger denies `UPDATE` and `DELETE`. |

> **Index Hygiene:** Never add standalone indexes that duplicate `UNIQUE` constraints or leftmost prefixes of composite indexes. Every critical query must be verified via `EXPLAIN (ANALYZE, BUFFERS)` against skewed synthetic data (see Section 11).

---

## 5. Request Lifecycle, Geographic Matching & Wave Engine

### 5.1 Request State Machine

```mermaid
stateDiagram-v2
    [*] --> PENDING_HOSPITAL_APPROVAL : Family submits phone-verified ticket
    [*] --> ACTIVE : Verified hospital creates urgent request

    PENDING_HOSPITAL_APPROVAL --> ACTIVE : Hospital approves & broadcasts
    PENDING_HOSPITAL_APPROVAL --> REJECTED : Hospital rejects (with reason)
    PENDING_HOSPITAL_APPROVAL --> EXPIRED : TTL elapsed without review

    ACTIVE --> PAUSED_TARGET_MET : active_pledge_count >= target_pledge_count
    PAUSED_TARGET_MET --> ACTIVE : Donor cancels (reopen next/current wave)

    ACTIVE --> FULFILLED : Hospital marks fulfilled
    PAUSED_TARGET_MET --> FULFILLED : Hospital marks fulfilled
    ACTIVE --> CLOSED : Hospital closes manually
    PAUSED_TARGET_MET --> CLOSED : Hospital closes manually
    ACTIVE --> EXPIRED : Urgency TTL elapsed (6h / 24h / 72h)
    PAUSED_TARGET_MET --> EXPIRED : Urgency TTL elapsed

    FULFILLED --> [*]
    CLOSED --> [*]
    EXPIRED --> [*]
    REJECTED --> [*]
```

**Default Urgency Expiry Windows:**
- `CRITICAL`: **6 hours**
- `URGENT`: **24 hours**
- `PLANNED`: **72 hours**

Hospital staff may extend an active request's `expires_at` (capped and audited) or close/fulfill it with one click.

### 5.2 End-to-End Family → Hospital → Wave → Check-In Flow

```mermaid
sequenceDiagram
    actor Family
    actor Hospital
    actor Donor
    participant API as Django API
    participant DB as PostGIS + Procrastinate
    participant Worker as Procrastinate Worker
    participant Gateway as Push / SMS Adapters

    Family->>API: Request OTP & submit ticket (admitting verified hospital)
    API->>DB: Store PENDING_HOSPITAL_APPROVAL + tracking_token_hash
    API-->>Family: Return opaque private tracking URL (once)

    Hospital->>API: Poll /hospital/queue (10s) & click Approve & Broadcast
    API->>DB: Transaction: set ACTIVE + enqueue Wave 1 job (on_commit)
    Worker->>DB: Claim Wave 1 job (SKIP LOCKED)
    Worker->>DB: PostGIS ST_DWithin(5 km) + ISOGROUP + eligible + cap
    Worker->>DB: Insert donation_alerts (chunks of 500, ON CONFLICT DO NOTHING)
    Worker->>Gateway: Send Web Push (+ SMS fallback) with request summary

    Donor->>API: Accept alert (confirm quick eligibility self-check)
    API->>DB: Transaction: lock request, create donor_pledge + one-time PIN/QR, increment active_pledge_count
    API-->>Donor: Display hospital directions + one-time check-in code/QR
    Note over API,DB: If active_pledge_count >= target_pledge_count,<br/>transition request to PAUSED_TARGET_MET

    Donor->>Hospital: Arrives and presents one-time PIN/QR
    Hospital->>API: Submit check-in code to mark Donated (or Deferred at site)
    API->>DB: Transaction: create donation, update donor last_donation_at & next_eligible_at, increment completed_donation_count, write audit_log
    Hospital->>API: Click Fulfilled
    API->>DB: Transition FULFILLED + enqueue cancellation alerts
    Worker->>Gateway: Notify remaining pledged/unfulfilled alerted donors
```

### 5.3 ABO/Rh Whole-Blood / RBC Compatibility Matrix

Wave 1 targets **exact isogroup** donors first; Wave 2+ widens to all **medically compatible whole-blood / RBC** groups while excluding `UNKNOWN` blood types.

| Recipient Blood Group Needed | Wave 1 (`ISOGROUP`) | Wave 2+ (`COMPATIBLE`, incl. Wave 1 for wider radius) |
| --- | --- | --- |
| `O-` | `O-` | `O-` |
| `O+` | `O+` | `O+`, `O-` |
| `A-` | `A-` | `A-`, `O-` |
| `A+` | `A+` | `A+`, `A-`, `O+`, `O-` |
| `B-` | `B-` | `B-`, `O-` |
| `B+` | `B+` | `B+`, `B-`, `O+`, `O-` |
| `AB-` | `AB-` | `AB-`, `A-`, `B-`, `O-` |
| `AB+` | `AB+` | `AB+`, `AB-`, `A+`, `A-`, `B+`, `B-`, `O+`, `O-` |

*(If a partner hospital explicitly requests an exact-match override, an optional `require_isogroup_only` flag restricts Wave 2+ to radius expansion only.)*

### 5.4 Default Expanding Wave Schedule (City-Configurable)

| Wave | Radius (Yaoundé default) | Match Mode | Trigger Offset |
| --- | --- | --- | --- |
| Wave 1 | `5 km` | `ISOGROUP` | Immediate on `ACTIVE` |
| Wave 2 | `15 km` | `COMPATIBLE` | `+12 min` (if still `ACTIVE` and under `target_pledge_count`) |
| Wave 3 | `30 km` | `COMPATIBLE` | `+24 min` (if still `ACTIVE` and under `target_pledge_count`) |

### 5.5 Spatial Query Discipline (PostGIS + GeoDjango)
Every wave queries candidates **solely inside PostgreSQL/PostGIS** (zero Python O(N × M) matching loops):
1. Filter donors in `request.city_id` with `is_available = TRUE`, `blood_group = ANY(%s)`, `next_eligible_at <= CURRENT_DATE` (or `NULL`), and `(daily_alert_window_date < CURRENT_DATE OR daily_alert_count < city.daily_alert_cap)`.
2. Exclude donors who already have a `donation_alerts` row for `request_id` (`NOT EXISTS`).
3. Spatial match using `ST_DWithin` on `geography(Point, 4326)` in meters. Prefer a **`UNION` of two independent GiST-backed branches** (one on `location_home`, one on `location_work`) rather than a single `OR` predicate — our 25,000-row PostGIS benchmark showed `OR` can steer PostgreSQL onto the composite B-tree index with `ST_DWithin` as a post-filter (`rows=1` mis-estimate), whereas `UNION` / `<->` KNN cleanly preserves partial GiST index scans at 100× scale.
4. Order nearest-first (`ST_Distance`), cap candidate batch per wave (e.g., max `200` alerts for Wave 1 scaled by `target_pledge_count`, preventing mass SMS blasts in dense hubs), insert `donation_alerts` in chunks of **500 rows** with `ON CONFLICT (request_id, donor_id) DO NOTHING`, and atomically update `donor_profiles.daily_alert_count` inside the same short transaction.
5. **Never hold a DB transaction open during external Push/SMS HTTP calls.** Commit alert rows as `PENDING`, then dispatch outside the transaction with strict timeouts (connect `3s`, read `8s`), jittered retries, and delivery status updates.

### 5.6 Procrastinate Worker Reliability
- **Transactional enqueue:** All wave and cancellation jobs are deferred via `transaction.on_commit(...)` so workers never observe uncommitted rows and requests never strand silently.
- **Idempotency & locking:** Jobs carry a Procrastinate `lock` key (`wave:<request_id>:<wave_number>`) so retries or concurrent reopen triggers coalesce safely.
- **Crash recovery & stale-job reaper:** Periodic maintenance task every 5 minutes scans for `alert_waves` stuck in `RUNNING > 5 min`, transitions expired requests to `EXPIRED`, expires overdue `donor_pledges` (reopening waves if needed), and purges expired OTPs/tokens/rate-limit buckets.
- **Cancellation notices:** Transitioning a request to `FULFILLED`, `CLOSED`, or `EXPIRED` enqueues a batch notification to active pledged donors (and recently alerted donors who have not responded) so people do not travel needlessly.
- **Deferral at site:** If a hospital marks a pledged donor `DEFERRED_AT_SITE`, staff can optionally set a generic `eligible_after` date (no medical reason recorded), decrement `active_pledge_count`, and automatically reopen the request wave if below `target_pledge_count`.

---

## 6. Security, Privacy & Sensitive Health-Data Governance

### 6.1 Data Minimization Policy
| Allowed Fields | Explicitly Forbidden in MVP |
| --- | --- |
| Blood group (`self_declared` / `hospital_verified`) | HIV, Hepatitis B/C, syphilis, or any screening lab results |
| Last donation date & derived `next_eligible_at` | Diagnosis codes, clinical notes, or medical deferral reasons |
| Optional sex field solely for cooldown default (`UNSPECIFIED` allowed) | National ID / CNI scans or permanent government ID numbers |
| Generic `eligible_after` date (no reason text) | Raw continuous GPS location breadcrumbs / travel history |
| Coarse snapped home/work cell (~250–500 m) | Patient full name / clinical diagnosis on family tickets |

### 6.2 Encryption & Key Management
- **App-layer AES-256-GCM field encryption:** Applied to `phone_enc`, `email_enc`, `family_phone_enc`, `totp_secret_enc`, and Web Push subscription endpoint/key fields. Ciphertexts carry a version prefix (`v1:<base64>`) to support zero-downtime key rotation via a `SecretKeyProvider` interface (env key in dev/MVP, KMS/Vault in prod).
- **HMAC-SHA256 blind indexes:** Used for exact-match lookups (`phone_bidx`, `email_bidx`) using a dedicated pepper key separated from the encryption key.
- **One-way hashes:** Passwords use **Argon2id**; OTP codes, check-in codes, refresh tokens, and family tracking tokens store only **HMAC-SHA256 / SHA-256** digests.
- **Coordinate privacy:** Saved pins are snapped server-side to an approximate **~0.003° (~330 m) grid cell** before persisting to PostGIS. **Donor coordinates, full phone numbers, and emails are never returned in hospital or admin API responses.** Hospitals see only: pledge alias/first name, blood group, verification status, approximate distance band (e.g., `< 5 km`), and pledge/check-in status.

### 6.3 Authentication & Authorization (RBAC)
- **Donors:** Passwordless Phone OTP (6-digit, `5 min` TTL, max `5` attempts) → short-lived JWT access token (`15 min`) + rotating refresh token cookie (`HttpOnly`, `Secure` in prod, `SameSite=Lax`, `14 day` TTL). Refresh rotation locks the row with `SELECT ... FOR UPDATE` and allows a **15-second grace window** so concurrent browser tabs do not falsely trigger family revocation.
- **Family Requesters:** Phone OTP verification (`purpose=FAMILY_TICKET`) issues a short-lived single-use submission token (`15 min`). Submitting creates the ticket and returns an opaque **256-bit tracking token** once for `/track/<token>`. No persistent family account is created.
- **Hospital Staff:** Email + Argon2id password + MFA-ready TOTP hooks (`mfa_enabled`, `/auth/mfa/*` endpoints). Every hospital query is strictly scoped to `request.user.hospital_id` **and** requires `hospital.status == 'VERIFIED'` for broadcast/approval actions.
- **Platform Admins:** Dedicated role (`PLATFORM_ADMIN`) with MFA-ready hooks; React Admin Portal exposes hospital verification, audit logs, city configs, and aggregate counts only—never raw donor PII or coordinates.

### 6.4 Immutable Audit Logging & Data Rights
- Every sensitive mutation (hospital verify/suspend, request create/approve/reject/extend/close/fulfill, check-in/donated/deferred, role change, city config change, donor export/delete) writes to `audit_logs` inside the same transaction.
- Database permissions for the application runtime role revoke `UPDATE` and `DELETE` on `audit_logs` (supplemented by a defensive `BEFORE UPDATE OR DELETE` trigger).
- Metadata payloads pass through an explicit allowlist scrubber so phone numbers, OTPs, tracking tokens, and coordinates can never enter logs.
- **Donor Data Rights:**
  - `GET /api/v1/donor/export/` returns a structured JSON export of the donor's own profile, alerts, pledges, and donation history (rate-limited).
  - `DELETE /api/v1/donor/me/` hard-deletes phone, email, coordinates, push subscriptions, and open tokens, revokes all sessions, cancels active pledges (reopening affected waves if needed), and sets `donations.donor_id = NULL` so anonymized hospital completion counts remain consistent.
- **Legal Note:** Before launching publicly in Cameroon, confirm exact obligations regarding personal data protection, health-data hosting/residency, medical confidentiality, and informed-consent wording with local legal counsel and partner blood banks.

---

## 7. API Surface & OpenAPI Contract

All endpoints live under `/api/v1/` and publish an **OpenAPI 3.1** schema via **`drf-spectacular`**, consumed by the frontend to generate a strongly typed TypeScript client.

### 7.1 Standards
- **Pagination:** Keyset/cursor pagination (`?cursor=...&limit=25`, `max_limit=100`).
- **Correlation IDs:** Middleware propagates or generates `X-Request-ID` on every response and structured JSON log line.
- **Idempotency:** Write endpoints prone to mobile retries (`POST /hospital/requests/`, `POST /requests/family/`, `POST /hospital/requests/{id}/checkin/`) accept an optional `Idempotency-Key` header.
- **Error Envelope:** `{ "code": "string", "message": "localized string", "details": {}, "request_id": "uuid" }`.
- **Health Probes:**
  - `GET /health/live` — lightweight process liveness (`200 OK`, no DB call).
  - `GET /health/ready` — verifies pooled DB/PostGIS connectivity (`SELECT 1` + PostGIS version check); returns `503 Service Unavailable` if degraded.

### 7.2 Endpoint Groups

| Group | Key Endpoints | Auth / Role |
| --- | --- | --- |
| **Auth** | `POST /auth/otp/request/`, `POST /auth/otp/verify/`, `POST /auth/login/`, `POST /auth/refresh/`, `POST /auth/logout/`, `GET /auth/me/`, `POST /auth/mfa/enroll/`, `POST /auth/mfa/verify/` | Public / Authenticated |
| **Public Reference** | `GET /cities/`, `GET /cities/{slug}/hospitals/` (verified only, minimal public info) | Public |
| **Family Tickets** | `POST /family/tickets/otp/request/`, `POST /family/tickets/otp/verify/`, `POST /family/tickets/`, `GET /family/tickets/track/{token}/` | OTP proof / Opaque token |
| **Donor** | `GET/PATCH /donor/profile/`, `PUT /donor/availability/`, `PUT /donor/location/`, `GET /donor/alerts/`, `POST /donor/alerts/{id}/accept/`, `POST /donor/alerts/{id}/decline/`, `POST /donor/pledges/{id}/cancel/`, `GET /donor/donations/`, `POST/DELETE /donor/push-subscriptions/`, `GET /donor/export/`, `DELETE /donor/me/` | `DONOR` |
| **Hospital** | `GET /hospital/summary/` (denormalized counters), `GET /hospital/queue/`, `POST /hospital/queue/{id}/approve/`, `POST /hospital/queue/{id}/reject/`, `GET/POST /hospital/requests/`, `GET /hospital/requests/{id}/`, `POST /hospital/requests/{id}/checkin/`, `POST /hospital/requests/{id}/defer-pledge/`, `POST /hospital/requests/{id}/extend/`, `POST /hospital/requests/{id}/fulfill/`, `POST /hospital/requests/{id}/close/` | `HOSPITAL_STAFF` (scoped to `hospital_id`) |
| **Admin** | `GET /admin/summary/`, `GET /admin/hospitals/`, `POST /admin/hospitals/{id}/verify/`, `POST /admin/hospitals/{id}/suspend/`, `GET /admin/audit-logs/`, `GET/PATCH /admin/cities/{id}/` | `PLATFORM_ADMIN` |

*(Public Swagger/ReDoc UI is disabled in production builds unless explicitly toggled for internal staging.)*

---

## 8. Pluggable Notification Adapter Architecture

```python
# backend/apps/notifications/sms.py & push.py (implemented interfaces)
class SMSProvider(Protocol):
    def send_sms(self, *, to_e164: str, body: str, idempotency_key: str) -> SMSDeliveryResult: ...

class WebPushProvider(Protocol):
    def send_push(self, *, subscription: PushTarget, payload: dict[str, Any]) -> PushDeliveryResult: ...
```

- **`ConsoleSMSProvider` / `InMemorySMSProvider` (dev & CI):** Prints/records structured delivery stubs (redacting OTPs in non-local envs) so the full OTP, family-ticket, and wave-alert loops run end-to-end without paid SMS credits.
- **Production SMS adapters (implemented via `httpx` with `3s`/`8s` timeouts & jittered retries):** `AfricasTalkingSMSProvider`, `TwilioSMSProvider`, and `OrangeCameroonSMSProvider` (thread-safe OAuth2 token cache) — selected and configured solely via environment variables.
- **`VapidWebPushProvider`:** Uses `pywebpush` (`2.3.0`) with VAPID keys (`ConsoleWebPushProvider` / `InMemoryWebPushProvider` in dev/CI); classifies `404`/`410` responses as `gone=True` without retry and auto-prunes dead subscriptions.
- **Fallback logic:** Wave alerts run strictly outside DB transactions: Web Push first for `push_opt_in` donors, automatic SMS fallback when push does not deliver, and **dual Push + SMS** for `CRITICAL` urgency when `sms_opt_in = TRUE`.
- **Bilingual GSM-7 templates:** Implemented in `apps/notifications/templates.py` with GSM 03.38 7-bit basic validation/transliteration, kept strictly `≤ 160` chars and free of patient-identifying details (ward/notes/names never included).

---

## 9. Frontend Architecture & Design System (React + Vite PWA)

### 9.1 Tech Choices & Route Structure
- **Framework:** React 19 + Vite 6 + TypeScript + Tailwind CSS v4 (design tokens defined in CSS custom properties in `frontend/src/index.css`).
- **API Client:** Strongly typed `apiFetch` client (`src/api/client.ts`, `src/api/endpoints.ts`) backed by generated OpenAPI 3.1 TypeScript types (`frontend/openapi.yml` → `frontend/src/api/schema.d.ts`, **77 schemas**). Includes single-flight `401` refresh rotation and `Idempotency-Key` support. Access JWT stays strictly in memory (`src/context/AuthContext.tsx`); refresh token stays in an `HttpOnly` cookie.
- **i18n:** `i18next` + `react-i18next` (`fr` default fallback when browser locale is French, `en` otherwise), persistent switcher in header, exact key parity enforced by `src/__tests__/i18n.test.ts`, `Intl.DateTimeFormat` locked to `Africa/Douala`.
- **PWA:** `vite-plugin-pwa` with Workbox `injectManifest` strategy and custom service worker (`src/sw/sw.ts`) providing installable manifest, precached offline app shell (`self.__WB_MANIFEST`), SPA navigation fallback (denylist `/api/` and `/health/` matching `frontend/nginx.conf`), Web Push `push` / `notificationclick` handlers, and `PwaUpdatePrompt` reload toast.
- **Route tree (code-split via `React.lazy`):**
  - `/` — Bilingual landing, quick actions, and track-token lookup form
  - `/donor/*` — OTP Login, Alerts Inbox + self-check accept modal + local one-time PIN/QR (`qrcode` data URL), Pledges, Profile (`~330 m` Home/Work pin + Web Push), Donation History, JSON Export & Self-Erasure
  - `/request` & `/track/:token` — Phone-OTP family ticket wizard (`Idempotency-Key`) + 10s-polled live status tracker
  - `/hospital/*` — Argon2id + TOTP MFA Login, 10s-polled KPI summary, Family Approval Queue (overrides & reject), Direct Request creation, Request Detail w/ anonymized pledges, One-Time PIN/QR Check-In Desk, Generic Defer at Site, Extend/Fulfill/Close, MFA setup
  - `/admin/*` — Argon2id + TOTP MFA Login, 10s-polled KPI summary, Hospitals create/verify/suspend, debounced (`250 ms`) Immutable Audit Log Explorer w/ cursor pagination, Pilot Cities config editor, MFA setup

### 9.2 Performance & Resilience
- **Smart polling:** Active hospital queue/request dashboards, admin KPIs, and family tracking pages poll lightweight summary endpoints every **10 seconds** via `useVisibilityPolling`, automatically pausing when `document.hidden === true` and applying exponential backoff on transient failures.
- **Cancellation & debouncing:** Filter/search inputs use `useDebouncedValue` (`250 ms`) and `AbortController` so stale responses never overwrite fresh state.
- **Lazy loading:** All four role surfaces and `QrCodeBox` load as separate code-split chunks on demand.

### 9.3 Visual Design Tokens (Calm, Trustworthy Medical UI)
- **Surfaces:** Crisp off-white canvas (`#F8F9FA` / `#FFFFFF` cards) with subtle slate hairline borders (`#E2E8F0`).
- **Typography:** Deep slate/charcoal text (`#0F172A` primary, `#475569` secondary), tabular numerals (`tabular-nums`) for pledge counters, distances, and countdown timers.
- **Accent — Restrained Crimson/Burgundy:** Reserved exclusively for urgent blood requests, blood-group badges on active alerts, and primary CTAs (e.g., `#9F1239` / `#BE123C`).
- **Semantic Status — Sage/Emerald, Amber & Info Slate-Blue:** Verified hospitals / fulfilled requests / eligible donor state in sage/emerald (`#047857` / `#ECFDF5`); pending review / urgent caution in warm amber (`#B45309` / `#FFFBEB`); informational banners in slate/blue (`--color-info` / `--color-info-soft`).
- **Accessibility:** Minimum WCAG AA contrast, `≥ 44px` mobile touch targets, clear `:focus-visible` outlines, status never conveyed by color alone (always paired with icon + text label).

---

## 10. Repository Structure & Deployment Topology

```text
metsie-maya/
├── backend/
│   ├── config/                 # Django settings (base/dev/prod/test), urls, wsgi/asgi, gunicorn.conf.py
│   ├── apps/
│   │   ├── core/               # Crypto (AES-256-GCM + blind index), IdempotencyRecord, permissions, rate limit, health, audit, db.py
│   │   ├── cities/             # City config, Hospital models, public/admin APIs, seed_yaounde
│   │   ├── accounts/           # Users, OTP, JWT/refresh rotation, TOTP MFA, RBAC
│   │   ├── donors/             # Profiles, ~330 m snapping, partial GiST RunSQL, eligibility, export/erasure
│   │   ├── requests/           # Blood requests, family tickets, pledges, donations, check-in PIN/QR
│   │   ├── matching/           # ABO/Rh matrix, UNION ALL wave engine, Procrastinate tasks, donor alerts
│   │   └── notifications/      # Encrypted PushSubscription, VAPID Web Push, GSM-7 templates, SMS adapters
│   ├── scripts/                # verify_postgis_scale.py (25k-row PostGIS benchmark)
│   ├── tests/                  # 9 pytest modules (73 passing tests)
│   ├── Dockerfile              # Non-root appuser (uid 10001), pinned uv.lock
│   └── manage.py
├── frontend/
│   ├── openapi.yml             # Exported OpenAPI 3.1 schema (0 warnings)
│   ├── src/
│   │   ├── api/                # client.ts, endpoints.ts, generated schema.d.ts (77 schemas)
│   │   ├── context/            # In-memory AuthContext.tsx
│   │   ├── hooks/              # useVisibilityPolling, useDebouncedValue
│   │   ├── i18n/               # Exact-parity fr.json / en.json
│   │   ├── components/         # UI primitives, Layout, StaffLoginView, QrCodeBox, PwaUpdatePrompt
│   │   ├── features/           # home/, donor/, family/, hospital/, admin/
│   │   ├── sw/                 # Custom Workbox injectManifest Web Push service worker (sw.ts)
│   │   ├── utils/              # format.ts (Africa/Douala), push.ts
│   │   └── __tests__/          # HomePage, hooks, i18n, Surfaces integration tests
│   ├── nginx.conf              # Unprivileged Nginx SPA + /api/ & /health/ proxy + CSP/1 MB cap
│   ├── Dockerfile              # Multi-stage build → nginx-unprivileged:1.27-alpine
│   └── package.json
├── docs/
│   ├── ARCHITECTURE.md         # This specification
│   ├── BRANCHING.md            # Branch strategy & merged PR ledger (#1–#10)
│   └── DEVELOPMENT_PROCESS.md  # Full engineering process, pitfalls, verification ledgers & launch checklist
├── scripts/
│   └── audit_scalability.py    # Static Phase 1–6 guardrail checker
├── docker-compose.yml          # Local/dev orchestration (PostGIS, migrate job, API, worker, frontend)
├── docker-compose.scale.yml    # Multi-replica override (2 API + 2 workers behind Nginx LB)
├── Makefile                    # Dev/test/lint/schema/audit shortcuts
├── .env.example                # Non-secret sample configuration
└── README.md
```

### 10.1 Container & Startup Hardening
- **Safe migrations:** `docker-compose.yml` (and production deploys) run `manage.py migrate` and `procrastinate schema --apply` in a dedicated **one-shot init job** — booting API replicas never race migrations.
- **Non-root containers & lockfiles:** Both `backend/Dockerfile` and `frontend/Dockerfile` pin lockfiles and run as dedicated non-root `USER` accounts.
- **Proxy headers & limits:** Reverse proxy enforces `client_max_body_size 1m`, aligned read timeouts, gzip/brotli, `CSP`, `HSTS`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, and `COOKIE_SECURE=true` in production.
- **DB exposure & pooling:** PostgreSQL port is not exposed publicly in production; connection pool limits satisfy `(N_api_replicas * gun_workers) + (N_worker_replicas * worker_concurrency) < max_connections` (PgBouncer-ready; no session-level advisory locks on pooled HTTP paths).
- **Synthetic seed fixtures:** Management command seeds **clearly labeled synthetic Yaoundé hospitals and donors** across neighborhoods (for example, Mfoundi/Central, Bastos, Biyem-Assi, Essos, Mendong, Ngousso) so geographic wave expansion and compatibility matching are testable locally from day one.

---

## 11. Observability, Testing & Mandatory Verification Gates

### 11.1 Observability
- **Structured JSON logs** containing `timestamp`, `level`, `service`, `correlation_id`, `event`, and non-PII IDs (`request_id`, `hospital_id`, `wave_number`). Logging middleware/filters forbid phone numbers, emails, OTP codes, tracking tokens, and coordinates.
- **Core metrics** (Prometheus-ready endpoint on internal port): HTTP p95 latency by route, DB pool saturation, Procrastinate queue depth & job duration, SMS/Push delivery success/error counts, OTP verification failure spikes.

### 11.2 Automated Testing Strategy
- **Unit tests:** ABO/Rh matrix (all 64 pairs), cooldown/deferral date math, privacy grid snapping, AES-256-GCM roundtrip + key-version prefix + blind-index determinism, state-machine transition guards.
- **Integration tests:** GeoDjango `ST_DWithin` wave expansion (`5 → 15 → 30 km`), `2×` pledge buffer pause + cancel reopen, daily alert cap, duplicate-alert prevention (`UNIQUE`), check-in PIN consumption, donor erasure unlinking, OTP expiry/lockout, 15s refresh-token grace window, strict cross-hospital RBAC isolation, and **negative tests proving donor coords/phone never appear in hospital/admin JSON responses**.
- **Frontend tests:** FR/EN i18n key parity, family-ticket tracking flow, donor accept/cancel flow, hospital check-in flow.

### 11.3 Mandatory Delivery Verification Gates (Before Major Milestones)
1. **`EXPLAIN (ANALYZE, BUFFERS)` Spatial & Dashboard Audit:** Run against a **skewed synthetic dataset (≥ 10× MVP, e.g., 25,000+ donors concentrated around central Yaoundé)** confirming GiST index usage on `ST_DWithin`, zero full-table scans on polled hospital dashboards, and bounded latency.
2. **Bulk Ingestion / Dispatch Test:** Insert/dispatch **> 10,000 rows** in a single operation (synthetic donor seeding / wave stress test) confirming chunked writes (`500–1,000` rows), `= ANY(...)` parameter safety, and bounded memory.
3. **Multi-Replica Smoke Test:** Boot **2 API replicas + 2 Procrastinate worker replicas** against shared PostGIS with zero shared local disk; verify concurrent wave scheduling, token refresh rotation, and rate limits behave identically.
4. **Static Security & Hygiene Audit:** Confirm zero unpaginated list endpoints, zero raw PII/coords in serializers/logs, non-root lockfile-pinned container builds, and passing `ruff` / `pytest` / `tsc` / `npm run build` checks.

---

## 12. Open Operational Items Before Public Pilot Launch
- Confirm exact medical cooldown intervals and donor self-check wording with a partner hospital/blood bank in Yaoundé.
- Select and contract production SMS provider(s) for Cameroon (Orange / MTN deliverability testing via Africa's Talking, Twilio, or direct aggregator).
- Review personal data protection, consent text (FR/EN), and hosting/residency obligations with local legal counsel.
- Provision KMS/secret manager keys, VAPID keys, TLS certificates, automated PostgreSQL backups with restore drills, and break-glass MFA enforcement.
