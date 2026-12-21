# CHANGELOG

## 2026-12-21

- Generated the internal MinIO root password through V3 service secrets and made the Langfuse S3 upload credentials reference the same value.

## 2026-12-17

- Declared an optional internal port mapping for the bundled MinIO S3 API (`9000`), disabled by default and without domain support.

## 2026-12-08

- Fix the web health check to use the container hostname instead of a loopback address that the image does not listen on.

## 2026-12-04

- Migrated to the V3 service schema with instance-specific dependency addresses and a 32-byte encryption key.

## 2026-11-26

- Split installation guidance into `help.init` (first-start prerequisites) and `help.login` (sign-in steps).

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-10

- Updated Langfuse community images and supported versions from 4.59 to 4.77.
- Langfuse v4.77 removes automatic tokenization; review the upstream release notes for impact.

## 2026-11-03

- Declared the three internal PostgreSQL, ClickHouse, and Redis dependencies; excluded MinIO object storage from database declarations.
- Inherited standard PostgreSQL/ClickHouse sources and declared Redis's default account with the REDIS_AUTH password source used by its startup command.
- Preserved the documented internal-only scope; runtime configuration and image versions are unchanged.

## 2026-10-15

- Restored the archived `langfuse` package to active maintenance and rebuilt it into a real Langfuse v4 self-hosted package based on the official docker-compose deployment.
- Replaced the leftover WordPress template content in `.env` and `docker-compose.yml` with the Langfuse service topology: `langfuse-web`, `langfuse-worker`, PostgreSQL 17, ClickHouse, Redis 7 and MinIO.
- Wired the shared secrets (`NEXTAUTH_SECRET`, `SALT`, `ENCRYPTION_KEY`), PostgreSQL, ClickHouse, Redis and S3/MinIO settings, and declared the shared password seed `W9_POWER_PASSWORD`.
- Published only the web console; all databases and object storage stay internal to the app network. Added a main-container healthcheck on `/api/public/health` and an app-specific validation check.
- Fixed single-node startup: set `CLICKHOUSE_CLUSTER_ENABLED=false` so ClickHouse migrations use non-replicated tables (the default cluster mode needs ClickHouse Keeper), and completed the `LANGFUSE_S3_EVENT_UPLOAD_*` / `LANGFUSE_S3_MEDIA_UPLOAD_*` bucket, region and prefix variables required by the worker.
