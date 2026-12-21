# CHANGELOG

## 2026-12-21

- Documented the web installation-wizard first-start flow on the public endpoint.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-03

- Declared the bundled MySQL dependency with standard database/account sources for installer display.
- Did not invent native connection mappings or external providers for the installation wizard; runtime configuration and image versions are unchanged.

## 2026-10-22

- Confirmed the Drupal package stays on the stable `11.4-apache` line, which resolves to upstream `11.4.11`.
- Updated the bundled database from MySQL `8.0` (EOL 2026-04-30) to the supported MySQL `8.4` LTS line.

## 2026-10-13

- Confirmed the Drupal package stays on the stable `11.4-apache` image line while upstream Drupal 11 latest stable is `11.4.9`.
- Fixed version metadata drift so `variables.json` matches the shipped image tag and generated documentation.

## 2026-09-30

- Updated Drupal from `11.2.2-apache` to `11.4-apache`.
- Normalized `.env` and `docker-compose.yml` to current repository policy.
- Added app-specific validation coverage for the installer path.
