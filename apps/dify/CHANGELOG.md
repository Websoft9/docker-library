# CHANGELOG

## 2026-12-21

- Documented the setup-page first-start flow on the public endpoint.
- Updated Dify to 1.21.0 with matching API, worker, Web, WebSocket, plugin daemon, sandbox, and Agent backend/local sandbox images.
- Added the Agent services, authentication tokens, isolated sandbox networks, initialized storage permissions, and new Nginx/SSRF proxy routes required by the upstream deployment.
- Declared the Agent server secret with the V3 unpadded base64url generator so each deployment receives a unique 32-byte key.
- Updated bundled Weaviate to 1.39.13 and documented the staged upgrade requirement for existing 1.27.0 data.

## 2026-12-04

- Migrated service topology and existing connection settings to V3.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Declared one PostgreSQL component with main/plugin database names, authenticated internal Redis, and internal Weaviate; API keys are not account/password metadata.
- Kept all stores internal-only; removed the external PostgreSQL provider and connection mappings, recorded the default postgres account without adding initialization variables solely for metadata.
- Restored initialization references to the original application values while preserving current native consumer wiring and normalized variable references rather than reverting user changes.
- Removed unnecessary application env-file injection into PostgreSQL and Redis, preserved explicit Redis authentication, and normalized variable references without changing images.
- Resolved the access-port false positive in the shared validator, preserving the existing port mapping. Static configuration checks passed without deployment or live database verification.

## Release
### Fixes and Enhancements
