# CHANGELOG

## 2026-12-14

- Replace the fixed fresh-install version with Strapi 5.66.0. Its Admin dependencies include the design system's `./next` export required by the admin panel build. Keep the existing Node.js 22 image and database configuration.

## 2026-12-04

- Migrated to the V3 service schema while preserving the default image, initialization, and storage.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-09-22
- Rebuild the Strapi package from the official Strapi 5 npm distribution because upstream no longer publishes official container images.
- Replace the legacy Strapi 3 + MySQL package with a self-built Strapi 5.54.0 application on Node 22.
- Switch storage to bundled SQLite persisted in `strapi_data`, and persist uploads separately in `strapi_uploads`.
- Auto-create the first administrator on first start from `W9_LOGIN_USER` and `W9_LOGIN_PASSWORD`.
- Add `tests/cases.yml` to validate the Strapi admin route instead of the root path.
- Note: this package is for fresh Strapi 5 deployments; existing Strapi 3 data is not a drop-in in-place upgrade target.

## 2026-09-23
- Remove the `build` section from `docker-compose.yml` so runtime deployment consumes a prebuilt `websoft9dev/strapi` image instead of building during `docker compose up`.
- Keep `Dockerfile` and package sources in-repo as the image build source for maintainers and image publishing workflows.

## 2026-09-24
- Make `config/database.js` select the database client from `DATABASE_CLIENT` (sqlite default, postgres, mysql) with env-driven connection settings.
- Bundle the `pg` and `mysql2` drivers in the `websoft9dev/strapi` image so external PostgreSQL/MySQL works without a custom build.
- Document the optional external database and its empty-database/data-migration caveat in `.env`, `README.md`, `Notes.md`, and `variables.json`.
