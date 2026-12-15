# CHANGELOG

## 2026-12-04

- Migrated to service-centric metadata and separated the scaffold version (`NEXTJS_VERSION`) from the Node runtime image tag.

## 2026-11-17

- Migrated `access` to the V2 port-group array (`nextjs` referencing native `"${PORT}"`).
- Removed `W9_HTTP_PORT`, `W9_HTTP_PORT_SET`, and `W9_URL`; switched `docker-compose.yml`, `src/entrypoint.sh`, and `src/start.sh` to standard native `PORT` (`3000`) with literal default host port `9001`.

## 2026-11-03

- Declared the optional external DATABASE_URL input for PostgreSQL/MySQL/MariaDB connections used by uploaded application code.
- Preserved the no-database default and existing environment pass-through; runtime files and image versions are unchanged.

## 2026-10-12

- Updated the default Next.js scaffold version to `16.4.0`.
- Kept the runtime package shape unchanged so existing user projects still build and start the same way.

## 2026-09-15

- Added the initial Next.js runtime package, based on the official Node image.
- Added a runtime scaffold entrypoint that creates a default Next.js 16.3.5 project when the source directory is empty.
- Added automatic package-manager detection (`npm` / `pnpm` / `yarn`), dependency install, production build, and `next start` execution for uploaded user source code.
- Split the deploy flow into ordered hooks under `src/entrypoint.d/` plus a `src/start.sh`, with a user hook directory at `${APP_DIR}/.w9/entrypoint.d/` and an optional `${APP_DIR}/.w9/start.sh` override.
- Added a main-container healthcheck and app-local metadata, tests, and catalog data for the runtime/scaffold workflow.
- Added a commented `DATABASE_URL` example in `.env` and documented how to connect an external database from server-side code.
