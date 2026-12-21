# CHANGELOG

## 2026-12-21

- Generated the initial Moodle administrator password through V3 service secrets and documented the first-start credential.

## 2026-12-04

- Migrated to the V3 service schema, preserving native Moodle administrator initialization and the bundled MariaDB service.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-03
- Declared the MariaDB dependency and existing native connection inputs, explicitly using the package's MYSQL_* initialization sources for database names and accounts.
- Kept the fixed database type, first-install behavior, runtime configuration, and image versions unchanged.

## 2026-10-30

- Update Moodle to 5.3.

## 2026-09-17

- Switch to the upstream `elestio/moodle:v5.2.2` image and remove the local Dockerfile and entrypoint.
- Align environment variables with the image (`MOODLE_DATABASE_*`, `MOODLE_HOST`, `MOODLE_USERNAME`, ...).
- Keep PHP overrides by mounting `src/php.ini` to `/usr/local/etc/php/conf.d/zz-websoft9.ini`; document the image's PHP configuration locations and the `PHP_INI-*` mechanism.
- Add an app healthcheck, `tests/cases.yml`, and repository catalog data.
