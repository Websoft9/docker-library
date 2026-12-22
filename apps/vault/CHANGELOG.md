# CHANGELOG

## 2026-12-22

- Replaced the log credential regex with `lines: 50`, so consumers show the first 50 container log lines for the user to extract the root token.

## 2026-12-04

- Migrated to service-centric metadata and declared the dev-mode root token from container logs without changing startup behavior.

## 2026-11-26

- Added `help.init` and `help.login` describing the dev-mode root token printed in the container logs and how to use it with the UI, CLI and API.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-10

- Updated Vault from `2.1` to the approved `2.2` image tag.
- Set `disable_mlock` in local configuration and removed the `IPC_LOCK` capability per Vault 2.2 container guidance.

## 2026-09-20

- Updated Vault from `1.21` to `2.1`, the latest stable upstream minor (upstream `2.1.1`).
- Pinned `W9_VERSION` to `2.1` and declared it in `variables.json`.
- Kept the package in Vault dev mode (`server -dev`), matching the current image default.
- Replaced the legacy `W9_LOGIN_GET_TOKEN` hint with a declarative `variables.json.credentials.token` source (`container-log`, pattern `Root Token:`).
- Aligned `.env` and `docker-compose.yml` with current repository policy: braced variable references, inline published-port comment, and the `.env` section banner with a Docs URL.
- Removed the obsolete `version:` key and the `# image:` / `# docs:` source comments; moved `VAULT_LOCAL_CONFIG` into `.env`.
- Added a healthcheck against `/v1/sys/health`.
- Added `tests/cases.yml` with a Vault health check.
- Added upstream releases and documentation references to `variables.json`.
- Regenerated `README.md`.
