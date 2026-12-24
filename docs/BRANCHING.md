# Metsié-Maya — Branching & Feature Roadmap

All work follows short-lived feature branches targeting `main` via pull request. Never push directly to `main`.

## Foundation

- `main` — stable, reviewed baseline (contains `docs/ARCHITECTURE.md` after PR #1).
- `chore/repo-scaffold` — organizes the monorepo root, Docker Compose stack, Django/GeoDjango backend skeleton, and React/Vite bilingual PWA skeleton. **Merge with a merge commit** (not squash) so every feature branch created from it stays cleanly aligned.

## Feature Branches (Rooted at `chore/repo-scaffold`)

| Order | Branch | Scope |
| --- | --- | --- |
| 1 | `feat/core-security-auth` | AES-256-GCM field encryption & HMAC blind index, Postgres rate-limit buckets, custom `User` model, Phone OTP auth, JWT + 15s-grace rotating refresh tokens, Argon2id staff/admin login + MFA hooks, immutable `audit_logs`. |
| 2 | `feat/cities-hospitals` | `cities` & `hospitals` PostGIS models, Yaoundé synthetic seed fixtures, public verified-hospital endpoints, admin hospital verify/suspend workflow. |
| 3 | `feat/donors-privacy` | `donor_profiles`, `~330 m` privacy grid snapping, cooldown/deferral dates, availability toggle, self-service JSON export & erasure. |
| 4 | `feat/requests-family-flow` | `blood_requests` state machine, phone-verified family tickets + opaque 256-bit tracking URL, hospital approval queue, pledge buffer, one-time check-in PIN/QR & `donations` logging. |
| 5 | `feat/matching-wave-engine` | ABO/Rh compatibility matrix, PostGIS `ST_DWithin` GiST queries, Procrastinate expanding waves (`5 → 15 → 30 km`), daily alert cap, stale-job reaper, cancellation alerts. |
| 6 | `feat/notifications-adapters` | Pluggable `SMSProvider` (console/mock + production seams), `WebPushProvider` (VAPID), bilingual GSM-7 FR/EN templates, Push-to-SMS fallback routing. |
| 7 | `feat/frontend-pwa-surfaces` | Calm medical design tokens, generated OpenAPI TypeScript client, bilingual PWA service worker, Donor app, Family ticket/tracker, Hospital console, dedicated React Admin portal. |

## Recommended Workflow

1. Check out the target feature branch and verify `docs/ARCHITECTURE.md` for schema/API contracts.
2. Rebase onto `main` after upstream dependency branches merge (`git fetch origin && git rebase origin/main`).
3. Keep PRs focused and include tests, i18n key parity (`fr`/`en`), and `EXPLAIN (ANALYZE, BUFFERS)` notes for spatial/dashboard queries.
4. Run `make lint && make test` before opening each PR.
