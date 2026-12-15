# CHANGELOG

## 2026-12-04

- Migrated the existing service topology and initialization settings to V3.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Declared PostgreSQL, Elasticsearch, and Redis dependencies, excluding Memcached and application/helper containers.
- Recorded the script-created ZAMMAD_DB/ZAMMAD_DB_USER/ZAMMAD_DB_PASS sources separately from the PostgreSQL bootstrap account, preserving W9_RCODE provenance.
- Mapped existing PostgreSQL inputs shared by all application services; kept Elasticsearch and Redis internal with their confirmed unauthenticated configuration.
- Kept initialization scripts, runtime configuration, and image versions unchanged.

## 2026-09-20
- Update Zammad from 6.5 to 7.1 and switch the image to the official `ghcr.io/zammad/zammad`.
- Rework `docker-compose.yml` and `.env` to the current upstream stack: PostgreSQL 17, Redis 8.10, Memcached 1.6, and a dedicated non-superuser `zammad` role/database provisioned on first init.
- Bundle Elasticsearch 9 and enable it (`ELASTICSEARCH_ENABLED=true`) so search, reports, and attachment indexing work out of the box; scope the ES index namespace to the instance (`ELASTICSEARCH_NAMESPACE=${W9_ID}`) so multiple deployments can safely share one external ES; administrator account is created through the first-run setup wizard.
- Add `tests/cases.yml` with a guided-setup API smoke check.
