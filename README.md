# Metsié-Maya

**Metsié-Maya** is a bilingual (French / English) blood donor network for Cameroon connecting verified hospitals and blood banks with compatible nearby donors for urgent blood needs—addressing geographic matching, reliable alert delivery, and sensitive health-data privacy.

## Documentation

- [Architecture Specification](docs/ARCHITECTURE.md) — product scope, scale contract, PostGIS domain schema, ABO/Rh expanding-wave engine, security & privacy governance, API contract, and delivery verification gates.

## Planned Stack

- **Backend:** Django + Django REST Framework + GeoDjango + `drf-spectacular`
- **Database / Spatial / Queue:** PostgreSQL + PostGIS + Procrastinate
- **Frontend:** React + Vite + TypeScript bilingual (FR/EN) PWA
- **Orchestration:** Docker Compose

## Status

Architecture specification drafted (`docs/ARCHITECTURE.md`). Implementation scaffolding begins once the spec is reviewed and approved.
