# CHANGELOG

## 2026-12-21

- Generated the internal MinIO access and secret keys through V3 service secrets instead of hardcoding `minioadmin`, and passed them to Milvus through the official `MINIO_ACCESS_KEY_ID` and `MINIO_SECRET_ACCESS_KEY` variables.

## 2026-12-04

- Migrated to the V3 service schema with instance-specific etcd and MinIO addresses, preserving volume initialization and port defaults.

## 2026-11-20

- Set the `metrics` port group (container `9091`, metrics/WebUI) to `public: false` per the V3 minimum-exposure policy in `docs/app-package-redesign-spec.md`, so only the `19530` gRPC endpoint is published by default. The upstream compose port mappings are left unchanged.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-14

- Updated Milvus from `v2.6.3` to `v3.0.3`, the latest stable upstream release.
- Followed the upstream `v3.0` standalone compose changes: added the `milvus-volume-init` one-shot volume ownership step, bumped etcd to `v3.5.25`, switched MinIO to the upstream `milvusdb/minio` image, and used the `mc ready local` MinIO healthcheck.
- Aligned `.env` with the current repository layout and documented the Milvus image environment section.
- Added inline purpose comments to the published ports and braced `${VAR}` references in `docker-compose.yml`.
- Added `tests/cases.yml` with `/healthz` and `/webui/` reachability checks.
- Added upstream releases, compose, and docs references to `variables.json`.
- Regenerated `README.md` from `variables.json`.
