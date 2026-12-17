# CHANGELOG

## 2026-12-17

- Declared optional internal port mappings for Bulker (`3042`) and Rotor (`3401`), disabled by default and without domain support.

## 2026-12-09

- Pin Console, Bulker, Rotor, and Ingest to 2.11.0 and remove the Console EE connection for fresh Compose installations. Do not downgrade existing installations or reuse volumes initialized by newer releases.
- Verified first login and delivery of a test event to the bundled PostgreSQL on empty volumes.

## 2026-12-07

- Keep the shared password source for bundled PostgreSQL, MongoDB, and ClickHouse in rendered instances.

## 2026-12-04

- Migrated the existing service topology and initialization settings to V3.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-13

- Added `env_file: .env` to the main `console` service (`${W9_ID}`) so runtime `W9_*` metadata variables are loaded on container startup.

## 2026-11-04

- Declared internal PostgreSQL, MongoDB, and ClickHouse dependencies with their existing service environment sources; excluded Redpanda.
- Recorded the postgres and admin database names without mistaking the newjitsu PostgreSQL schema for another database.
- Kept all three stores internal-only and removed external providers and connection mappings.
- Restored original console, rotor, bulker, and ingest connection expressions; removed variables added solely for external databases without changing initialization or guessing new keys.
- Preserved default connections and image versions; passed static configuration and regression checks without deployment or live database verification. PostgreSQL 14 still reaches EOL on 2026-11-12.

## 2026-09-15
- Added a new Jitsu 2.15 app package based on the official Docker Compose core stack.
- Bundled PostgreSQL, MongoDB, ClickHouse, and Redpanda with Jitsu Console, Bulker, Rotor, and Ingest.
- Documented the upstream limitation that full functions, profile builders, and connector syncs require Kubernetes.
