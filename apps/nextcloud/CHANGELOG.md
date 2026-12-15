# CHANGELOG

## 2026-12-10

- Switched fresh installations and external database bindings to PostgreSQL, bundling PostgreSQL 18. Existing MySQL data is not migrated.

## 2026-12-04

- Migrated to the V3 service schema with native MySQL bindings, preserving first-run administrator setup and the bundled database.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04
- Wired native MySQL connection inputs through `.env` while preserving bundled database initialization defaults.
- Declared the internal MySQL dependency and external MySQL/MariaDB inputs; image versions are unchanged.
- Deployment and live connection validation were not performed.

## 2026-10-12
- Updated Nextcloud to `35.0`.
- Kept the bundled MySQL image on `8.4`, which remains supported by Nextcloud 35.
- Added app-local functional test metadata for deploy validation.

## 2026-09-08
- Updated Nextcloud to `34.0`.
- Updated the bundled MySQL image from `8.0` to `8.4`.
- Added current upstream metadata and first-startup-only notes for the initial admin credentials.
- Normalized `.env` and `docker-compose.yml` to current repository policy and Nextcloud 34 requirements.
- Regenerated the README.
