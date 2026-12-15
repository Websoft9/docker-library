# CHANGELOG

## 2026-12-04

- Use service-centric metadata and declare the native `TRIVY_TOKEN` as the API credential. Retain the server command, published port, and database cache volume.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-09-21

- Switch Trivy from CLI shell mode to **server mode** (`trivy server --listen 0.0.0.0:4954`).
- Bump `aquasec/trivy` from `0.68.1` to `0.74.0`.
- Publish the server API on `${W9_HTTP_PORT_SET}` and persist the vulnerability database in the `trivy_cache` volume.
- Enable token authentication through `TRIVY_TOKEN`, carried by `W9_LOGIN_PASSWORD` so the interface can display it.
- Add a `/healthz` healthcheck and an app-specific `tests/cases.yml`.
- Remove the unused scan-path mount (`W9_SCAN_PATH_SET`) that only applied to the CLI shell mode.
