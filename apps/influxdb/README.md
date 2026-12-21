# InfluxDB on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **InfluxDB**.
2. In the **Access** tab, get the login URL and credentials.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. For the default `2.9`/`latest` edition, open `http://<host>:8086` and sign in with the initial administrator credentials shown on the Access tab. The first start creates the administrator account, organization `websoft9`, bucket `default`, and operator token from `DOCKER_INFLUXDB_INIT_*` settings in `.env`.
2. Use the Data Explorer to write and query time-series data, or connect with the `influx` CLI / HTTP API on port `8086`. API clients use the operator token from the `db` endpoint credential.
3. For the `3-core` edition, use the HTTP API on port `8181` with `Authorization: Bearer <token>`; the generated admin token is shown as the `api` endpoint credential. InfluxDB 3 Core has no built-in UI.

### Change Password

For `2.9`/`latest`, change the password in the app under **Settings > Account**. The `DOCKER_INFLUXDB_INIT_*` values only initialize an empty data volume; changing them later does not update an existing installation. For `3-core`, manage admin tokens with the `influxdb3` CLI or API.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [InfluxDB Docker image](https://hub.docker.com/_/influxdb) and makes some improvements below.

<!-- W9_NOTE_START -->
The image tag is pinned to `2.9`. The `latest` tag currently resolves to the 2.9 line; pin `2.9` for production.

Configuration is declared in `src/config.yml`, mounted to `/etc/influxdb2/config.yml`. Precedence is CLI flags > environment variables > this file; `INFLUXD_*` variables can also be set in `.env`. Because the mounted file replaces the image default config, it keeps the official persistent paths (`bolt-path`, `engine-path`, and `nats-port`) explicit. The mount is read-write because the image entrypoint chowns files in `/etc/influxdb2`.

The routing and first-start setup follow the official InfluxDB v2 Docker Compose example. Package deviations: the image is pinned to `2.9`, the Compose service and volume names stay `influxdb`/`influxdb-data` for compatibility, V3 consumers inject generated secrets through `.env` instead of Compose secrets files, the package mounts a declared `src/config.yml`, and adds a healthcheck.

The first start creates the initial administrator, organization, bucket, and operator token from `DOCKER_INFLUXDB_INIT_MODE=setup` and the other `DOCKER_INFLUXDB_INIT_*` variables. These variables only apply to an empty data volume; changing them later does not reset an existing account or token.

InfluxDB 2.8 introduced hashed API tokens and a BoltDB schema upgrade. Upgrading from 2.7 or earlier is supported, but downgrading back below 2.8 erases all API tokens, so keep backups before moving an existing instance.

InfluxDB 3 Core ships a complete, standalone Compose configuration in `versions/3-core/`, with its own `.env`. Run the following from the app directory:

```bash
cd versions/3-core
docker compose -p influxdb3 up -d
```

3 Core serves the HTTP API on `8181` and has no built-in UI. Its Compose follows the official InfluxDB 3 Core example for the data and plugin paths (`/var/lib/influxdb3/data` and `/var/lib/influxdb3/plugins`) and adds the preconfigured admin token flow. The package generates a per-instance `INFLUXDB3_ADMIN_TOKEN` secret; `src/preset-admin-token.sh` writes the official `--admin-token-file` JSON with mode `0600` before the image entrypoint starts. This uses the V3 `.env` secret contract instead of a static Docker secret file. The package keeps a healthcheck, adding `--disable-authz=health` so `/health` remains probeable, and publishes the API port for the Websoft9 access model instead of binding only host loopback.

The root `services` describe the default `2.9` package, and `3-core` declares its own map in `versionServices` with a complete Compose and `.env` under `versions/3-core/`. A consumer must resolve declarations by the selected version before resolving access; one that reads only the root `services` would publish port `8086` and must not install `3-core`.

Do not switch an existing 2.x instance to 3 Core by changing its image tag, and do not reuse a 2.x data volume for it. For an existing 3 Core deployment, the `influxdb-data` volume remains mounted as the data directory and the new `influxdb-plugins` volume stores plugins; reuse the original Compose project name to keep existing data.

Validation (Docker 29.1.3 and Compose 2.40.3 on Ubuntu 26.04, 2026-12-21) covered fresh-volume standalone Compose deployments for both editions: the `2.9` first-start setup signed in with the generated administrator credentials and returned the `websoft9` organization and `default` bucket; `3-core` loaded the packaged preconfigured admin token file, passed `/health`, created a database, and completed authenticated line-protocol write and SQL query. The packaged authenticated write/query test passed for both editions, and written data survived container recreation on the same volume. App Store installation was not re-validated in this run.
<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 2.9, latest, 3-core.

The `latest` tag is not guaranteed to remain valid; pin a specific version for production.


### Ports

| Purpose | Port |
| --- | --- |
| InfluxDB HTTP API and UI | 8086 |

Version-specific Compose:

| Version | Purpose | Port |
| --- | --- | --- |
| 3-core | InfluxDB 3 Core HTTP API | 8181 |


### Data Directory


Data is persisted in the `influxdb-data` volume, mounted at `/var/lib/influxdb2`.


### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration is overridden by mounting `./src/config.yml` to `/etc/influxdb2/config.yml`.


## References

- [InfluxDB Administrator Guide](https://support.websoft9.com/docs/influxdb) by Websoft9

- [Docker Hub image](https://hub.docker.com/_/influxdb)

- [Releases](https://github.com/influxdata/influxdb/releases)

- [Official docs](https://docs.influxdata.com/influxdb/v2/install/)

- [Official docs](https://docs.influxdata.com/influxdb/v2/install/use-docker-compose/)

- [Official docs](https://docs.influxdata.com/influxdb/v2/reference/)

- [Official docs](https://docs.influxdata.com/influxdb/v2/admin/)

- [Official docs](https://docs.influxdata.com/influxdb3/core/install/)

- [Official docs](https://docs.influxdata.com/influxdb3/core/get-started/)

- [Official docs](https://docs.influxdata.com/influxdb3/core/admin/tokens/admin/preconfigured/)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.

**Initial setup did not run?**
- `DOCKER_INFLUXDB_INIT_*` variables only apply to an empty data volume. For an existing instance, use the existing credentials or reset the account and token in the app/CLI.
<!-- W9_TROUBLESHOOT_END -->
