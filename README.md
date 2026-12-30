# Metsié-Maya

**Metsié-Maya** is a bilingual (French / English, `Africa/Douala`) blood donor network for Cameroon connecting verified hospitals and blood banks with compatible nearby donors for urgent blood needs—addressing geographic matching, reliable alert delivery, and sensitive health-data privacy.

> **Status:** **MVP v1 Complete** — all 7 feature slices and hardening milestones (PRs `#1`–`#10`) are merged on `main`. See the [Pre-Pilot Launch Checklist](docs/DEVELOPMENT_PROCESS.md#9-pre-pilot-production-launch-checklist-yaoundé) before onboarding live facilities.

## Documentation

- [Architecture Specification](docs/ARCHITECTURE.md) — product scope, scale contract, PostGIS domain schema, ABO/Rh expanding-wave engine, security & privacy governance, OpenAPI contract, frontend design system, and delivery verification gates.
- [Development Process](docs/DEVELOPMENT_PROCESS.md) — complete engineering record from `/grill-me` discovery through PR `#10` (all 7/7 MVP slices), invariants enforced, real pitfalls fixed, verification ledgers, known dependency notes, and pre-pilot launch checklist.
- [Branching & Feature Roadmap](docs/BRANCHING.md) — branch strategy, complete merged PR ledger (`#1`–`#10`), and post-MVP workflow conventions.

## MVP Surfaces (Bilingual `fr` / `en` PWA)

| Surface | Route(s) | Auth | Capabilities |
| --- | --- | --- | --- |
| **Public Home** | `/` | Public | Overview, surface navigation, language switcher (`FR`/`EN`), quick track-token lookup |
| **Family Flow** | `/request`, `/track/:token` | Phone OTP / 256-bit token | No-account emergency ticket wizard (`Idempotency-Key`), live 10s-polled status tracker |
| **Donor App** | `/donor/*` | Phone OTP + JWT | Alerts inbox, self-check accept modal, one-time PIN/QR code, pledges, `~330 m` Home/Work pin, Web Push enrollment, donation history, JSON export & self-erasure |
| **Hospital Console** | `/hospital/*` | Argon2id + TOTP MFA | 10s-polled KPI summary, family approval queue (overrides & reject), direct urgent requests, anonymized pledges, one-time PIN/QR check-in desk, generic site deferral, extend/fulfill/close |
| **Admin Portal** | `/admin/*` | Argon2id + TOTP MFA | 10s-polled KPI summary, hospital create/verify/suspend, debounced (`250 ms`) immutable audit-log explorer w/ cursor pagination, pilot city parameter editor |

## Repository Layout

```text
metsie-maya/
├── backend/                    # Django 5.2 + DRF + GeoDjango + Procrastinate (uv.lock)
│   ├── config/                 # Split settings (base/dev/prod/test), urls, gunicorn.conf.py
│   ├── apps/                   # core, cities, accounts, donors, requests, matching, notifications
│   ├── scripts/                # verify_postgis_scale.py (25k-row PostGIS benchmark)
│   ├── tests/                  # 9 pytest modules (73 passing tests)
│   └── Dockerfile              # Non-root appuser, pinned uv.lock
├── frontend/                   # React 19 + Vite 6 + TypeScript + Tailwind v4 + i18next PWA
│   ├── openapi.yml             # Exported OpenAPI 3.1 schema (0 warnings)
│   ├── src/
│   │   ├── api/                # Typed client (client.ts, endpoints.ts, generated schema.d.ts)
│   │   ├── components/         # Calm medical UI primitives, Layout, StaffLoginView, QrCodeBox, PwaUpdatePrompt
│   │   ├── context/            # In-memory AuthContext (no JWTs in localStorage)
│   │   ├── features/           # Code-split surfaces: home, family, donor, hospital, admin
│   │   ├── hooks/              # useVisibilityPolling, useDebouncedValue
│   │   ├── i18n/               # Exact-parity fr.json & en.json
│   │   ├── sw/                 # Custom Workbox injectManifest Web Push service worker (sw.ts)
│   │   ├── utils/              # Africa/Douala formatting & Web Push subscription helpers
│   │   └── __tests__/          # 4 Vitest suites (8 passing tests)
│   ├── nginx.conf              # Unprivileged Nginx SPA + /api/ & /health/ proxy + CSP/1 MB cap
│   └── Dockerfile              # Multi-stage build → nginx-unprivileged:1.27-alpine
├── docs/                       # ARCHITECTURE.md, BRANCHING.md, DEVELOPMENT_PROCESS.md
├── scripts/                    # audit_scalability.py (static Phase 1–6 guardrail checker)
├── .github/workflows/          # CI workflow (PostGIS backend + frontend)
├── docker-compose.yml          # Local stack: PostGIS, migrate init job, API, worker, frontend
├── docker-compose.scale.yml    # Multi-replica override: 2 API + 2 workers behind Nginx LB
├── Makefile                    # Common dev/test/lint/schema/audit shortcuts
└── .env.example                # Non-secret environment template (SMS, VAPID, DB, crypto)
```

## Quickstart

```bash
cp .env.example .env
make up
make seed   # Optional: idempotently seed synthetic Yaoundé city & hospitals
```

Services bind locally on `127.0.0.1`:
- Frontend PWA (Nginx proxy): `http://localhost:8080`
- Django API & OpenAPI Docs (dev only, disable via `ENABLE_API_DOCS=false`): `http://localhost:8000/api/v1/docs/`
- Health probes & metrics: `/health/live` · `/health/ready` · `/metrics` (bearer-gated via `METRICS_TOKEN` outside `DEBUG`)
- PostGIS: `127.0.0.1:5432`

## Common Commands

```bash
make up             # Start PostGIS, migrate job, API, worker, and frontend
make up-scale       # Start multi-replica stack (2 API + 2 workers behind Nginx LB)
make migrate        # Run Django + Procrastinate migrations
make seed           # Seed synthetic Yaoundé pilot data
make schema         # Export OpenAPI 3.1 schema & regenerate frontend/src/api/schema.d.ts
make lint           # Backend ruff + frontend eslint & tsc --noEmit
make audit          # Run scripts/audit_scalability.py static checks
make verify-scale   # Run 25,000-row Yaoundé PostGIS EXPLAIN (ANALYZE, BUFFERS) benchmark
make test-backend   # pytest (73 tests; requires GIS libs or Docker container)
make test-frontend  # Vitest (8 tests across 4 files, incl. FR/EN parity & all 4 surfaces)
make down           # Stop all containers
```

## Security & Privacy Highlights

- **Non-diagnostic data only:** stores blood group, cooldown dates, generic `eligible_after`, and `~330 m` (`0.003°`) snapped pins — zero HIV/hepatitis/lab results, diagnoses, deferral reasons, or ID scans.
- **Encryption & hashing:** AES-256-GCM (`v1:` prefix, domain-separated AAD) for phones, family phones, idempotency bodies, and push endpoints/keys; peppered HMAC-SHA256 blind indexes; SHA-256 digests for refresh and tracking tokens; Argon2id + optional/recommended TOTP MFA for staff & admins.
- **Browser session safety:** access JWT strictly in memory (`AuthContext`), refresh token in `HttpOnly` cookie with 15s-grace rotation, single-flight `401` refresh retry, local QR data URLs (CSP `img-src 'self' data:`).
- **Immutable auditing:** append-only `audit_logs` enforced by a PostgreSQL `BEFORE UPDATE OR DELETE` trigger with strict metadata allowlisting and PII scrubbing.
- **Safe notifications:** Push-first with automatic SMS fallback (`CRITICAL` sends both), `404`/`410` subscription auto-pruning, and bilingual GSM-7 SMS templates (`≤ 160 chars`, zero patient PII).
