# CHANGELOG

## 2026-12-04

- Migrated to the V3 service schema with native MySQL bindings, preserving the database initialization SQL and Distribution Wizard.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-03
- Declared the MySQL dependency and existing native connection inputs, inheriting standard database and account sources.
- Kept the MySQL image variant, runtime configuration, and image versions unchanged.

## 2026-09-20

- Update XWiki to 18.7 (latest stable) and the bundled MySQL to 8.4 LTS.
- Connect as the dedicated `xwiki` database user instead of `root`.
- Add `init: true` and a main-container healthcheck; default the web port to 9004.
- Refresh `variables.json`, README and Notes, and add a webapp smoke test.
