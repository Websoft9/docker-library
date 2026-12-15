# CHANGELOG

## 2026-12-04

- Use service-centric metadata, declare `JUPYTER_TOKEN`, and keep TensorBoard unpublished on platform installations.

## 2026-11-20

- Set the `tensorboard` port group (`6006`) to `public: false` per the V3 minimum-exposure policy in `docs/app-package-redesign-spec.md`, so JupyterLab remains the only default-published port. The upstream compose port mappings are left unchanged.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-05

- Updated Tensorflow community package from `2.20.0-jupyter` to `2.21.0-jupyter`.

## 2026-09-21

- Updated Tensorflow community package from `2.19.0-jupyter` to `2.20.0-jupyter`.
- Normalized `.env` and `docker-compose.yml` to current repository policy for variable formatting and port comments.
- Added app-specific functional test coverage metadata for the Jupyter entry path.

## 2026-09-23

- Filled the missing `variables.json` fields: `upstream.docs`, `access`, `credentials`, `env`, and `help`.
- Rewrote `README.md` to the current repository structure and removed the stale `Notes.md`.
- Replace the random startup token with a fixed token wired from `W9_LOGIN_PASSWORD` so the Access tab can show a stable login secret.
- Start TensorBoard automatically at container launch and move the default Jupyter working directory to `/tf/notebooks` so notebooks and logs land on the persisted volume.
- Seed a small `demo` TensorBoard run on first start (disable with `TENSORBOARD_DEMO=false`) and ship `tensorboard_demo.py` so the dashboard shows charts immediately.
- Fix the `PS1: unbound variable` startup crash caused by sourcing `/etc/bash.bashrc` under `set -u`.
- Declare the `admin` access surface (`/lab` on 8888) alongside `web` and `metrics`.
