# CHANGELOG

## 2026-12-21

- Documented the first-user administrator flow on the public endpoint.

## 2026-12-04

- Migrated to the V3 service schema, preserving the default image and optional Ollama and Chroma profiles.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Declared only the optional internal Chroma dependency, retaining its disabled-by-default profile and unconfigured connection inputs.
- Excluded application-internal SQLite and Ollama; did not invent database credentials, external support, or an active connection.
- Runtime configuration and image versions are unchanged.

## 2026-09-13
- Pinned the Open WebUI image to `0.11`; `main` is kept only as a rolling test option and is not guaranteed.
- Dropped the `cuda` edition and removed `docker-compose-gpu.yml`; added a note explaining the CUDA variant is out of scope for this package.
- Made `ollama` and `chroma` optional Docker Compose profiles that are not started by default and publish no host ports.
- Added a main-container healthcheck based on the image's `/health` endpoint.
- Wired `WEBUI_URL=http://${W9_URL}` and declared `W9_URL_REPLACE=true` so Open WebUI knows its public base URL for search-engine support and OAuth/SSO.
- Enriched `variables.json` `upstream` with releases and docs.
- Added `tests/cases.yml` with a `/health` functional check.
- Normalized `.env` and `docker-compose.yml` to current repository policy rules.
- Regenerated the README.
