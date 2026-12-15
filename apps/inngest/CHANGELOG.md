# CHANGELOG

## 2026-12-04

- Migrated to service-centric metadata and retained both the dashboard and Connect ports, with native event and signing keys.

## 2026-11-26

- Removed the empty `help.db` entry; the schema now rejects empty help values.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-03

- Declared the PostgreSQL dependency using the existing INNGEST_POSTGRES_URI input and standard database/account sources.
- Declared internal unauthenticated Redis using INNGEST_REDIS_URI; runtime configuration and image versions are unchanged.

## 2026-10-15

- Restored the archived `inngest` package to active maintenance and rebuilt it into a real Inngest self-hosted server package based on the official self-hosting docs and Docker image.
- Replaced the leftover WordPress template content in `.env` and `docker-compose.yml` with Inngest services: the main server (`inngest start`) plus bundled PostgreSQL 17 and Redis 7.
- Declared `INNGEST_EVENT_KEY` and `INNGEST_SIGNING_KEY` as package secrets, wired `INNGEST_POSTGRES_URI` and `INNGEST_REDIS_URI` to the bundled services, and added the official `inngest alpha doctor healthcheck` for the main container.
- Added the `/health` app-specific validation check and refreshed `variables.json` and the generated README.
- Fixed the Postgres wiring so the user and database are the fixed name `inngest` in both `INNGEST_POSTGRES_URI` and the bundled `postgres` service. The connection string no longer depends on `${W9_ID}`, so an instance renamed by the platform (for example `inngest_ssozr`) still authenticates.
