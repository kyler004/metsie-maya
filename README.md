# Metsié-Maya

**Metsié-Maya** is a bilingual (French / English) blood donor network for Cameroon connecting verified hospitals and blood banks with compatible nearby donors for urgent blood needs—addressing geographic matching, reliable alert delivery, and sensitive health-data privacy.

## Documentation

- [Architecture Specification](docs/ARCHITECTURE.md) — product scope, scale contract, PostGIS domain schema, ABO/Rh expanding-wave engine, security & privacy governance, API contract, and delivery verification gates.
- [Development Process](docs/DEVELOPMENT_PROCESS.md) — end-to-end engineering process from `/grill-me` discovery through PR #7, invariants enforced, pitfalls caught, verification ledger, and pre-pilot launch checklist.
- [Branching & Feature Roadmap](docs/BRANCHING.md) — branch strategy and ordered implementation slices.

## Repository Layout

```text
metsie-maya/
├── backend/              # Django 5.2 + DRF + GeoDjango + Procrastinate (uv.lock)
│   ├── config/           # Split settings (base/dev/prod/test), urls, wsgi/asgi
│   ├── apps/             # core, cities, accounts, donors, requests, matching, notifications
│   └── tests/            # pytest smoke tests
├── frontend/             # React 19 + Vite 6 + TypeScript + Tailwind v4 + i18next PWA
│   └── src/              # api, components, features (home/donor/family/hospital/admin), i18n
├── docs/                 # ARCHITECTURE.md, BRANCHING.md
├── .github/workflows/    # CI workflow (PostGIS backend + frontend)
├── docker-compose.yml    # Local stack: PostGIS, migrate job, API, worker, frontend
├── Makefile              # Common dev/test/lint/schema shortcuts
└── .env.example          # Non-secret environment template
```

## Quickstart

```bash
cp .env.example .env
make up
```

Services bind locally on `127.0.0.1`:
- Frontend PWA (Nginx proxy): `http://localhost:8080`
- Django API & OpenAPI Docs (dev): `http://localhost:8000/api/v1/docs/`
- Health probes: `/health/live` · `/health/ready`
- PostGIS: `127.0.0.1:5432`

## Common Commands

```bash
make lint           # Backend ruff + frontend eslint & tsc
make test-frontend  # Vitest suite (i18n parity + component smoke tests)
make test-backend   # pytest (requires GIS libs or Docker container)
make schema         # Export OpenAPI 3.1 schema & regenerate TS API types
make down           # Stop all containers
```
