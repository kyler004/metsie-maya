# Metsié-Maya — Branching & Feature Roadmap

All work follows short-lived feature branches targeting `main` via pull request. Never push directly to `main`.

## Foundation (Merged)

| PR | Branch | Merge SHA | Merged (UTC) | Scope |
| --- | --- | --- | --- | --- |
| **#1** | `docs/architecture` | `3aca624` | 2026-12-24 | Initial `docs/ARCHITECTURE.md` specification and `README.md`. |
| **#2** | `chore/repo-scaffold` | `1d56db1` | 2026-12-24 | Monorepo root, Docker Compose stack (one-shot `migrate` job), Django 5.2/GeoDjango backend skeleton, React 19/Vite 6 bilingual PWA skeleton, CI workflow, `Makefile`. |
| **#3** | `chore/scalability-hardening` | `10428c1` | 2026-12-24 | Postgres timeouts, `413` body guard, `/metrics`, `iter_chunks`, `docker-compose.scale.yml`, `scripts/audit_scalability.py`, 25k-row Yaoundé PostGIS benchmark, `useVisibilityPolling`, `useDebouncedValue`. |

## MVP v1 Feature Slices (All 7/7 Merged)

| Order | PR | Branch | Merge SHA | Merged (UTC) | Scope |
| --- | --- | --- | --- | --- | --- |
| 1 | **#4** | `feat/core-security-auth` | `e3130f7` | 2026-12-24 | AES-256-GCM field encryption & HMAC blind index, Postgres rate-limit buckets, custom `User` model, Phone OTP auth, JWT + 15s-grace rotating refresh tokens, Argon2id staff/admin login + TOTP MFA, immutable `audit_logs` + DB trigger. |
| 2 | **#5** | `feat/cities-hospitals` | `26a730b` | 2026-12-26 | PostGIS `City` & `Hospital` models, `User.hospital` FK promotion, `IsVerifiedHospitalStaff`, public verified-hospital endpoints, admin verify/suspend workflow, `seed_yaounde`. |
| 3 | **#6** | `feat/donors-privacy` | `0014def` | 2026-12-26 | `DonorProfile`, `~330 m` (`0.003°`) privacy grid snapping, `RunSQL` partial GiST indexes, cooldown/deferral dates, availability toggle, `donor_erasing` / `donor_export_collect` signals, self-service JSON export & erasure. |
| 4 | **#7** | `feat/requests-family-flow` | `bcac916` | 2026-12-27 | Encrypted `IdempotencyRecord`, Crockford Base32 check-in PIN/QR helpers, `BloodRequest`/`DonorPledge`/`Donation` state machine, phone-verified family tickets + opaque 256-bit tracking URL, hospital approval queue, `2×` pledge buffer auto-pause & auto-reopen, one-time check-in + `HOSPITAL_VERIFIED` update + site deferral, `docs/DEVELOPMENT_PROCESS.md`. |
| 5 | **#8** | `feat/matching-wave-engine` | `e2f0009` | 2026-12-27 | ABO/Rh compatibility matrix, `AlertWave` & `DonationAlert`, PostGIS `UNION ALL` candidate query (`idx_donor_home_gist` + `idx_donor_work_gist` / `idx_donor_match_btree`), chunked `psycopg.sql.SQL` inserts, daily alert cap w/ rollover, Procrastinate wave/cancellation/5-min reaper tasks, donor alert inbox/accept/decline. |
| 6 | **#9** | `feat/notifications-adapters` | `13aee9f` | 2026-12-29 | Encrypted `PushSubscription`, `pywebpush` VAPID adapter (`404`/`410` auto-prune), `httpx` production SMS gateway adapters (Africa's Talking, Twilio, Orange Cameroun), jittered retries, bilingual GSM-7 templates (`≤ 160 chars`, zero patient PII), Push-first + SMS fallback (`CRITICAL` dual send). |
| 7 | **#10** | `feat/frontend-pwa-surfaces` | `3e951d2` | 2026-12-29 | Exported `frontend/openapi.yml` & 77 generated TS schemas (`src/api/schema.d.ts`), single-flight `401` refresh `apiFetch`, in-memory `AuthContext`, custom Workbox `injectManifest` Web Push SW (`src/sw/sw.ts`), calm medical UI primitives, exact `fr`/`en` parity, all 4 bilingual PWA surfaces, Vitest integration tests. |

## Post-MVP Workflow Conventions

1. Branch from up-to-date `main` using descriptive prefixes (`feat/`, `fix/`, `chore/`, `docs/`).
2. Rebase onto `origin/main` before opening or merging pull requests (`git fetch origin && git rebase origin/main`).
3. Keep PRs focused and include tests, `fr`/`en` i18n key parity, `make schema` updates when API contracts change, and `EXPLAIN (ANALYZE, BUFFERS)` notes for spatial/dashboard queries.
4. Run `make lint && make audit && make test` before opening each PR.
