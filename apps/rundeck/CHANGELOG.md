# CHANGELOG

## 2026-12-04

- Migrated to service-centric metadata and declared the existing image login defaults and `RUNDECK_GRAILS_URL` binding.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-08

- Updated Rundeck from `5.17.0` to `6.2.1`.
- Normalized `.env` and `docker-compose.yml` to current repository policy requirements.
- Added app-specific validation coverage for the Rundeck login page.
