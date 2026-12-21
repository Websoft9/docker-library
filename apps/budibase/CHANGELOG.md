# CHANGELOG

## 2026-12-21

- Generated the initial Budibase administrator password and MinIO credentials through V3 service secrets, declared the initial login credential, and documented first-start behavior.

## 2026-12-17

- Declared optional internal port mappings for the MinIO S3 API (`9000`) and LiteLLM gateway (`4000`), disabled by default and without domain support.

## 2026-12-04

- Migrated to the V3 service schema with shared application secrets and instance-specific upstream addresses, preserving the proxy and backing services.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Declared internal CouchDB, authenticated Redis, and the separate LiteLLM PostgreSQL dependency; excluded MinIO and helper services.
- Kept all three stores internal-only and removed external providers and connection mappings.
- Restored the original app/worker/proxy and LiteLLM connection expressions and datastore initialization sources; removed inputs added solely for external databases.
- Preserved default credentials, images, volumes, commands, and dependencies; passed static configuration and regression checks without deployment or live database verification.

## 2026-10-13

- Updated Budibase from `3.13.28` to the current official self-hosted `latest` image line.
- Aligned the compose stack with the current official self-hosted topology, including LiteLLM and its PostgreSQL dependency.
- Brought `.env`, `docker-compose.yml`, and metadata into current repository policy shape and added app-specific validation cases.
