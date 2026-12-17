# CHANGELOG

## 2026-12-16

- Added PostgreSQL 11-17 and 19 install versions. The root Compose and `.env` cover PostgreSQL 11-17 with the data volume mounted at `/var/lib/postgresql/data`; PostgreSQL 18 and 19 share `versions/19/` through `versionDirs` for the `/var/lib/postgresql` layout. Removed the floating `latest` option.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-09-11
- Updated the supported version list to `18` and `latest` only, dropping the older majors (`9.6`-`17`).
- Changed the data volume to the official PostgreSQL 18 layout: mount `postgres` at `/var/lib/postgresql` and rely on the image default `PGDATA=/var/lib/postgresql/18/docker`.
- Documented the PostgreSQL 17 and below data path (`/var/lib/postgresql/data`) in `.env`, `docker-compose.yml`, and the README.
- Added concise major-version upgrade steps to the README.
- Moved the `POSTGRES_*` variables into `.env` and normalized `.env` / `docker-compose.yml` to current repository policy rules (braced `${VAR}` references, port purpose comment, removal of the obsolete `version` and source comments).
- Expanded `upstream` metadata with the official release and documentation sources.
- Regenerated the README.
