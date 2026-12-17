# CHANGELOG

## 2026-12-16

- Published the Enterprise distribution in the edition index. Enterprise declares `pullAuth` for the Oracle Container Registry and exposes only SQL*Net port `1521`; the root guide now reflects both published distributions.

## 2026-12-14

- Split the app into complete Community and Enterprise packages under one edition index. Enterprise remains unpublished pending authenticated acceptance.

## 2026-12-04

- Migrated to the V3 service schema, preserving the default image, SQL*Net and Enterprise Manager ports, and database storage.

## 2026-11-18

- Fixed the Enterprise variant's default SQL*Net and Enterprise Manager host ports.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-14

- No new upstream Oracle XE release is available; `container-registry.oracle.com/database/express` still publishes only `21.3.0-xe`, `18.4.0-xe`, and `latest`.
- Refreshed the package for current repository rules: normalized `.env` variable references to `${VAR}`, aligned the `.env` section layout, and documented the Oracle image environment section.
- Removed the obsolete compose `version` key and the legacy `# image:` / `# docs:` source comments, and added inline purpose comments to the published database and EM ports in `docker-compose.yml`.
- Added `tests/cases.yml` with a database listener check, since Oracle XE exposes no HTTP surface on `W9_HTTP_PORT_SET`.
- Regenerated `README.md` from `variables.json`.
