# CHANGELOG

## 2026-12-04

- Migrated to service-centric metadata with native administrator settings and retained the MariaDB and external database options.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-03
- Declared the MariaDB dependency and existing native inputs for MySQL/MariaDB connections, inheriting standard database and account sources.
- Kept runtime configuration and image versions unchanged; commented optional inputs are not declared as connected inputs.

## 2026-10-13

- Switched Dolibarr from the archived `tuxgasy/dolibarr` image to the maintained official `dolibarr/dolibarr` image.
- Updated the packaged Dolibarr target from `19.0.2` to `24.0.1`, matching the latest stable upstream release and the official Docker packaging.
- Wired `DOLI_URL_ROOT` to `${W9_URL}` with `W9_URL_REPLACE=true`, corrected the optional DB port variable name to `DOLI_DB_HOST_PORT`, and recorded both login seed variables as first-startup-only metadata for README generation.

## 2026-09-17

- Fixed the version drift: pinned `W9_VERSION` from `18` to `19.0.2`, matching `variables.json.edition` and the current upstream release.
- Replaced the non-standard `W9_MARIADB_VERSION` with `W9_DB_VERSION` and pinned the bundled MariaDB to `12.3` (LTS); `11.4` and `11.8` were also verified against Dolibarr 19.0.2.
- Normalized `.env` and `docker-compose.yml` to current repository policy: braced `${VAR}` references, a port purpose comment, no image/docs source comments, and no obsolete compose `version` key.
- Replaced the legacy `links` dependency with the shared `websoft9` network plus `depends_on`.
- Added `upstream.docs`, `variables.json.access`, `help.db`, and a login-page functional check in `tests/cases.yml`.
- Regenerated the README.
