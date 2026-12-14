# CHANGELOG

## 2026-12-04

- Use service-centric metadata and declare `ARANGO_ROOT_PASSWORD` as the first-start root credential.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-13
- Verified the upstream stable line remains ArangoDB 3.12 and refreshed the package metadata for the current stable release notes.
- Updated the app package to the current `.env` layout and metadata rules, including credential and first-startup-only declarations.
- Added app-local test cases metadata required by the current validation workflow.

## 2026-09-03
- Upgraded ArangoDB to the 3.12 line (float tag, tracking latest 3.12 patch).
- Regenerated the README via the app generator.
