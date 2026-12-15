# CHANGELOG

## 2026-12-14

- Listed `3-core` in the single community `edition` entry and moved its service declarations into `versionServices`, so the root `services` stay the default `2.9` package and `requirements` remain shared.

## 2026-12-11

- Moved the standalone InfluxDB 3 Core Compose configuration into `versions/3-core/` and added its own `.env` without changing the existing Compose volume or App Store editions.
- Removed the legacy platform variables and 2.x environment-file dependency from the standalone InfluxDB 3 Core Compose variant. It is not an App Store edition.
- Verified the 3 Core variant end to end on a clean test host: healthy start, `/health` `200`, authenticated write and query, and data retained after container recreation on the same volume.

## 2026-11-18

- Kept InfluxDB 3 Core as a standalone Compose deployment on `8181` instead of advertising it with the incompatible InfluxDB 2.x App Store access declaration.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-09-14
- Updated InfluxDB to `2.9`; `latest` now resolves to the 2.9 line.
- Added a main-container healthcheck on `/health`.
- Added `tests/cases.yml` with a `/health` functional check.
- Replaced the unused `influxdb2-config` volume with a read-only `./src/config.yml` mount at `/etc/influxdb2/config.yml`, so configuration is declared in the package instead of only documented.
- Removed the obsolete `Notes.md`; the configuration guidance now lives in `src/config.yml` and the README.
- Added the InfluxDB 3 Core variant: the `3-core` edition with `docker-compose.3-core.yml` and `.env.3-core` (HTTP API on `8181`, data in the `influxdb3-data` volume).
- Enriched `variables.json` `upstream` with releases and both InfluxDB 2.x and 3.x docs.
- Normalized `.env` and `docker-compose.yml` to current repository policy rules.
- Regenerated the README.
