# CHANGELOG

## 2026-12-04

- Migrated to the V3 service schema with native MySQL and setup inputs, preserving automatic installation on empty volumes.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-04

- Added the missing `W9_LOGIN_USER=admin` source for the existing native administrator username reference, restoring the login variable pair without rotating passwords.
- Declared internal/external MySQL through five existing first-install inputs, preserving independent initialization and the fixed `mysqli` driver.
- Left Compose and the entrypoint unchanged; static configuration checks passed without deployment, forced reinstallation, or existing-site migration.

## 2026-09-21
### Fixes and Enhancements
- Refresh `.env` to the current template layout and add the `TYPO3_*` first-run install variables.
- Normalize `docker-compose.yml` references to `${VAR}`, remove the image source comment, and annotate the published port.
- Regenerate `README.md` so the advertised version matches `13.4`.
- Add `tests/cases.yml` covering the TYPO3 backend login and install tool.
- Add upstream releases and official GitHub/docs references to `variables.json`.
- Pin the bundled MySQL dependency to the `8.4` LTS tag.
- Add non-interactive first-run install via `src/entrypoint.sh`; declare `W9_LOGIN_*` and `W9_URL_REPLACE`.
- Add a healthcheck to the main Typo3 container.
