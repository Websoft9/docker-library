# CHANGELOG

## 2026-12-21

- Generated the internal RustFS access and secret keys through V3 service secrets and made the LobeHub S3 credentials reference the same values.

## 2026-12-17

- Declared an optional internal port mapping for the RustFS S3 API (`9000`), disabled by default and without domain support.

## 2026-12-04

- Migrated to the V3 service schema with native database and object storage bindings, preserving the RustFS bucket initialization service.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Declared external PostgreSQL through the existing `DATABASE_URL`, retaining independent bundled initialization and internal Redis.
- Left Compose, `.env`, image versions, RustFS, and its initialization helper unchanged; preserved bundled `pg_search,pg_cron` preloading. External databases must satisfy the application's extension and permission requirements.
- Verified native input delivery, default configuration, and initialization isolation statically without deployment or live database verification.

## 2026-10-12

- Updated the main image from `lobehub/lobehub:2.2.17` to `lobehub/lobehub:2.2.19`.
- Restored the RustFS init helper to the pullable upstream `rustfs/rc:latest` image after `quay.io/minio/mc:latest` stopped resolving anonymously.
- Refreshed the generated package README so the supported version matches the validated image tag.

## 2026-09-12

- Renamed the app from `lobechat` to `lobehub` to follow the upstream rebrand, including the directory, trademark, `W9_ID`, and container names.
- Updated the main image from `lobehub/lobe-chat:1.143.2` to `lobehub/lobehub:2.2.17`.
- Reworked the package from the single-container client-database model to the upstream server deployment model with bundled PostgreSQL (`paradedb`), Redis, and RustFS S3-compatible storage.
- Replaced the `ACCESS_CODE` login pair with LobeHub 2.x auth (`AUTH_SECRET`, `KEY_VAULTS_SECRET`) and URL replacement via `APP_URL`.
- Added `src/bucket.config.json` for the RustFS bucket policy and removed the obsolete single-container compose.
- Switched the RustFS init image to `quay.io/minio/mc` because the `minio/mc` Docker Hub repository no longer exists.
- Fixed the main healthcheck to not follow the sign-in redirect, and preloaded `pg_cron` in the bundled PostgreSQL.
- Added `tests/cases.yml` to check the reachable `/signin` page instead of the redirecting `/`.
- Documented in the README troubleshooting section that an online community loading failure is caused by missing domain and HTTPS configuration.
