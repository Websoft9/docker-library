# CHANGELOG

## 2026-12-04

- Migrated to the V3 service schema with native `MSSQL_SA_PASSWORD` and an edition-based image tag, preserving Express and the data volume.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-09-22

- Update the default SQL Server image target from `2022` to `2025`.
- Keep the packaged version list limited to `2025` and `2022`.
- Replace deprecated `SA_PASSWORD` wiring with `MSSQL_SA_PASSWORD` and align `.env`/Compose files with current repository policy.
- Add upstream metadata and a sqlcmd-based smoke test for deployment validation.
