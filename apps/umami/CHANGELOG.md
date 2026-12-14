# CHANGELOG

## 2026-12-04

- Migrated to service-centric metadata with separate PostgreSQL passwords for initialization and application access. The initialization script no longer logs credentials.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-03

- Declared the PostgreSQL dependency and existing DATABASE_URL input, keeping the fixed database type out of connection mappings.
- Distinguished the PostgreSQL initialization/administration account from the script-created umami application account whose password comes from W9_RCODE.
- Kept the initialization script, runtime configuration, and image versions unchanged.

## 2026-09-20

- Update Umami to 3.4 and switch the image to the official `ghcr.io/umami-software/umami`.
- Add `TWO_FACTOR_ENCRYPTION_KEY` required by two-factor authentication.
- Model the bundled PostgreSQL version with `W9_DB_VERSION` and wait for a healthy database before starting the app.
- Default the web port to 9003; refresh `variables.json`, README, Notes and add a login/health test.
