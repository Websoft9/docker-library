# CHANGELOG

## 2026-12-04

- Migrated to service-centric metadata and retained the existing PAM account bootstrap using `USERNAME` and `PASSWORD`.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-10-30

- Updated JupyterHub to `6.1`.

## 2026-09-15

- Updated JupyterHub to `6.0`.
- Added the required `jupyterhub upgrade-db` step for JupyterHub 6 startup.
- Moved the persisted hub data directory from the incorrect `/var/www/html` mount to `/srv/jupyterhub`, and made the sqlite database path and cookie secret path explicit in `src/jupyterhub_config.py`.
- Normalized `.env` and `docker-compose.yml` to current repository policy, including braced `${VAR}` references, canonical app defaults, and a port purpose comment.
- Added `variables.json.access`, upstream documentation links, and a first-startup-only note for `W9_LOGIN_PASSWORD`.
- Added a login-page test case and regenerated the README.
