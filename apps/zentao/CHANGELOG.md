# CHANGELOG

## 2026-12-04

- Migrated to the V3 service schema with native MySQL bindings, preserving the original image, database account, and data volumes.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

# Changelog

## 2026-11-04

- Declared the MySQL dependency and existing ZT_MYSQL_* connection inputs, with conservative MySQL-only external support.
- Recorded the actual root-only account and independent initialization password source; runtime configuration and image versions are unchanged.

## 2026-09-20

- Update ZenTao community image from `21.7` to `22.6`.
- Normalize `.env` and `docker-compose.yml` to current repository policy, including braced variable references and dependency tag management.
- Add app-local test coverage metadata for the install-wizard flow.
