# CHANGELOG

## 2026-12-08

- Define the instance secret before expanding it into dashboard and API credentials.

## 2026-12-04

- Migrated to the V3 service schema while preserving the default image, initialization, and storage.

## 2026-11-26

- Removed the empty `help.db` entry; the schema now rejects empty help values.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-13
- Updated Hermes Agent to v2026.9.24 (image `nousresearch/hermes-agent`).
- Regenerated the README.

## 2026-09-17

- Initial package for Hermes Agent v2026.9.14 (image `nousresearch/hermes-agent`).
- Gateway service with supervised web dashboard (port 9119) and OpenAI-compatible API server (port 8642).
- Persistent named volume `hermes_agent_data` mounted at `/opt/data`.
- Dashboard basic-auth and API bearer key seeded from `W9_POWER_PASSWORD`.
