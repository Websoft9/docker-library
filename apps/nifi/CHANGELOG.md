# CHANGELOG

## 2026-12-04

- Use service-centric metadata with native single-user credentials and preserve the HTTPS host binding.

## 2026-11-26

- Split installation guidance into `help.init` (self-signed certificate warning on first access) and `help.login` (single-user sign-in).

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-12

- Rebuilt the broken NiFi package from the official `apache/nifi` Docker image.
- Switched the package to the current secure single-container HTTPS deployment model with single-user authentication.
- Added app-local HTTPS validation coverage and current upstream metadata.
