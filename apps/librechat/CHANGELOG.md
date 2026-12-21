# CHANGELOG

## 2026-12-21

- Documented first-user and admin-panel access guidance on the public endpoint.

## 2026-12-04

- Migrated service topology and existing connection settings to V3.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Declared internal MongoDB, Meilisearch, and PostgreSQL vector storage, preserving MongoDB's explicit no-auth configuration and LibreChat database name.
- Kept Meilisearch API keys outside account/password metadata and excluded the non-database admin-panel despite its image path.
- Kept all three stores internal-only and removed external providers and connection mappings.
- Restored the original API/RAG addresses and credentials and Meilisearch environment wiring; removed RAG variables added solely for external databases without changing bundled initialization.
- Preserved default connections, image versions, and Meilisearch API key handling; passed static configuration and regression checks without deployment or live database verification.

## 2026-10-12

- Hardened the packaged `v0.8.7` deployment with explicit generated secrets for the admin panel, Meilisearch, JWT, and credential storage.
- Mounted the package `.env` into the API container and set `LIBRECHAT_TEMP_CREDENTIALS_PATH` so generated temp credentials persist under `/app/data`.
- Aligned `src/librechat.yaml` back to the upstream `v0.8.7` config schema version and refreshed upstream metadata links.

## 2026-09-13

- Pinned the main image from the floating `latest` to `librechat/librechat:v0.8.7`.
- Switched the main image from `ghcr.io/danny-avila/librechat-dev` to the official `librechat/librechat` repository.
- Aligned the package with the current upstream deployment: added the `admin-panel` service, moved the vector database to `pgvector/pgvector`, and bumped MongoDB to `mongo:7.0` and Meilisearch to `v1.35`.
- Pinned the RAG API image to `ghcr.io/danny-avila/librechat-rag-api-dev-lite:v0.6.0` and restored `OPENAI_API_KEY=user_provided` so the RAG API starts.
- Wired `DOMAIN_CLIENT` and `DOMAIN_SERVER` to `${W9_URL}` and set `W9_URL_REPLACE=true`, fixing the URL replacement policy gate.
- Fixed the RAG API URL from `http://${W9_ID}-8000` to `http://${W9_ID}-rag:8000`.
- Added a main-container healthcheck against `/health`, converted all variable references to the braced form, and added the port purpose comments.
- Updated `src/librechat.yaml` to configuration version `1.3.16`.
- Declared `variables.json.access` with the `web` (`3080`) and `admin` (`3000`) container ports.
