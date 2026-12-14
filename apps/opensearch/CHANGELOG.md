# CHANGELOG

## 2026-12-07

- Check the Security plugin's unauthenticated health endpoint for `UP` instead of probing the authenticated API root.

## 2026-12-04

- Migrated to the V3 service schema with separate HTTPS API and Dashboards endpoints, service-based discovery, and a generated initial administrator password that meets the demo configuration requirements.

## 2026-11-26

- Split installation guidance into `help.init` (initial `admin` password source and empty-volume rule) and `help.login` (sign-in steps).

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-09
- update OpenSearch from 3 to 3.9.0 and add first-start-only password metadata
- align compose variable references, published port comments, and health check wiring with current policy
- add a smoke test for OpenSearch Dashboards and document the `vm.max_map_count` prerequisite
