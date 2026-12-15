# CHANGELOG

## 2026-12-07

- Pin new scaffolds to Laravel 13.44.1 so Composer can install them without bypassing security advisories. Existing projects are not upgraded by the scaffold.

## 2026-12-04

- Migrated to the V3 service schema. Framework selection uses `LARAVEL_VERSION`; the PHP image and SQLite defaults are unchanged.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-10

- Updated the Laravel framework package version from `13.35.0` to `13.40.0`.
- Refreshed the generated README so the supported version matches the scaffold target.

## 2026-11-03

- Declared optional external PostgreSQL/MySQL/MariaDB support through the existing DATABASE_URL input and runtime mapping.
- Preserved the unset default and SQLite fallback without declaring SQLite or an internal database; runtime files and image versions are unchanged.

## 2026-10-12

- Updated the Laravel framework package version from `13.31.0` to `13.35.0`.
- Refreshed the generated package README so the supported version matches the updated scaffold target.

## 2026-09-17

- Added a thin runtime orchestrator in front of the base image entrypoint so the unified `DATABASE_URL` is mapped to Laravel's `DB_CONNECTION`/`DB_URL` (the base `/etc/entrypoint.d/` scripts run in subshells and cannot export to the main process).
- Moved the package startup hooks under the runtime hook convention (user hooks at `/var/www/html/.w9/entrypoint.d/`, optional `/var/www/html/.w9/start.sh` override).
- Removed the bundled MySQL service; the default Laravel application now uses SQLite and needs no database.
- Added an optional `DATABASE_URL` in `.env` (`mysql://` or `postgres://`).

## 2026-09-15

- Reworked the package from a self-built `php:8.3-apache` image into the maintained `serversideup/php:8.3-frankenphp-debian` image (FrankenPHP application server), removing the custom `Dockerfile` and the old PHP build scripts.
- Added a bundled MySQL 8.4 service and exposed the Laravel database connection (`DB_*`) and application settings (`APP_*`) through `.env`.
- Added a `laravel_app` named volume for the application code, plus a one-shot `permissions` service that fixes ownership for `www-data`.
- Added `src/entrypoint.d/` startup scripts that scaffold a default Laravel 13 application on first start, create `.env`, generate `APP_KEY`, and run `composer install` when `vendor/` is missing.
- Declared `variables.json.access` for the web console (container port 8080).
- Decoupled the user-facing version from the image tag: `W9_VERSION` now carries the Laravel framework version (for appstore selection), the FrankenPHP image tag is hardcoded in `docker-compose.yml`, and the scaffold pins `laravel/framework` to `${W9_VERSION}`.
