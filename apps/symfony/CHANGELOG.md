# CHANGELOG

## 2026-12-07

- Use Symfony 8.1.12 for new projects and select a skeleton from the same minor release. Existing projects are not upgraded.

## 2026-12-04

- Migrated to the V3 service schema. Framework selection uses `SYMFONY_VERSION` without changing the PHP image.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-09

- Added a Symfony 8.1 runtime package using PHP 8.5 FrankenPHP and an initialized starter application.
- Fixed the starter app returning 404 on `/` caused by a production cache copied from the scaffold temp directory, and warm up the cache at container start.
- Added a default `public/favicon.ico` so browsers no longer fall back to the red-cross icon from Symfony's error page.
