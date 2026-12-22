# CHANGELOG

## 2026-12-22

- Replaced the log credential regex with `lines: 50`, so consumers show the first 50 container log lines for the user to extract the temporary admin password.

## 2026-11-26

- Split installation guidance into `help.init` (read the temporary admin password from the container logs) and `help.login` (sign-in steps).

## 2026-11-20

- Set the nine ingestion and forwarder port groups (beats, syslog TCP/UDP, raw TCP/UDP, GELF TCP/UDP, forwarder data/config) to `public: false` per the V3 minimum-exposure policy in `docs/app-package-redesign-spec.md`, so install only publishes the `9000` dashboard/API port and the collection ports are enabled on demand from the instance access panel. The upstream compose port mappings are left unchanged; `public` is a deployment policy.

## 2026-11-17

- Migrated `access` to the V2 port-group array covering the `graylog:9000` dashboard/API group (`rootUrl` mapped to `GRAYLOG_EXTERNAL_URL`) and the nine TCP/UDP ingestion and forwarder port groups.
- Replaced all `W9_*_PORT_SET`, `W9_HTTP_PORT`, `W9_URL`, and `W9_URL_REPLACE` aliases with literal default Compose port mappings and native `GRAYLOG_EXTERNAL_URL` (appending `/` in `docker-compose.yml` for `GRAYLOG_HTTP_EXTERNAL_URI`).

## 2026-11-04

- Declared only the known internal MongoDB service and graylog database used by Graylog and Data Node; no external databases are offered.
- Left managed Data Node search endpoint, TLS, and credentials unknown rather than guessing OpenSearch or treating commented ports, the management API, or Graylog login credentials as database evidence.
- Kept all runtime files unchanged; partial known metadata does not imply complete storage information or live credential verification.

## 2026-10-16

- Split `variables.json.credentials` into `credentials.initial` (preflight setup password from container logs) and `credentials.login` (steady-state password from `W9_LOGIN_PASSWORD`).

## 2026-10-13

- Upgrade Graylog community from 7.1 to 7.2.
- The bundled Data Node uses the shared `W9_VERSION` tag, so it stays aligned with the Graylog 7.2 release line.
- Keep MongoDB on 7.0: MongoDB 8.0.x exits during startup on Linux kernel 6.19-7.0.13 (MongoDB SERVER-121912 / SERVER-125742), and Graylog 7.2 supports MongoDB 7.x-8.0.x.

## 2026-09-29

- Upgrade Graylog community to 7.1.
- Align the bundled Data Node to the Graylog 7.1 release line.
- Keep MongoDB on 7.0: MongoDB 8.0.x exits during startup on Linux kernel 6.19-7.0.13 (MongoDB SERVER-121912 / SERVER-125742), and Graylog 7.1 supports MongoDB 7.x-8.0.x.
- Fix published UDP port mappings and refresh package metadata and app-specific validation coverage.
- Restore the `W9_LOGIN_USER` / `W9_LOGIN_PASSWORD` compatibility variables and declare the same steady-state `admin` / `admin` credential in `variables.json.credentials` (container-env), plus `help.login` to explain the one-time initialization step.
