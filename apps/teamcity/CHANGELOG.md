# CHANGELOG

## 2026-12-21

- Documented the TeamCity first-start setup and license flow on the public endpoint.

## 2026-12-04

- Migrated the server, agent, and MySQL service to the V3 service schema, preserving the interactive database setup.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-11-03

- Declared the bundled teamcity-mysql dependency with standard MySQL database/account sources for first-run setup.
- Did not treat the server or agent as databases or invent native connection mappings; runtime configuration and image versions are unchanged.

## 2026-09-21

- Update TeamCity to 2026.2 and the bundled MySQL to 8.4.
- Add upstream releases and official docs references to `variables.json`.
- Refresh `.env` to the current template layout; drop the obsolete `-XX:MaxPermSize` JVM flag.
- Normalize `docker-compose.yml` references to `${VAR}`, remove image source comments, and annotate the published port.
- Regenerate `README.md` so the advertised version matches `2026.2` and document first-run setup and agent authorization.
- Add `tests/cases.yml` and `tests/check.sh` covering the TeamCity HTTP endpoint.
- Add `W9_LOGIN_MYSQL_CONNECTION_STRING` so the Websoft9 console shows the MySQL connection string during first-run setup.
