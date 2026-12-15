# CHANGELOG

## 2026-12-04

- Migrated to the V3 service schema with native MySQL bindings, preserving the browser installer and the separate web, cron, and worker services.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Declared internal/external MySQL using the five existing native inputs shared by web, cron, and worker; bundled initialization remains independent.
- Resolved the variable-target-port false positive in the shared validator without changing Compose or `.env`.
- Static configuration checks passed without deployment or live database verification; bundled MySQL 8.0 remains EOL and is not upgraded in this change.

## Release
### Fixes and Enhancements
