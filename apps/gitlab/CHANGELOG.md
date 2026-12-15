# CHANGELOG

## 2026-12-04

- Migrated to the V3 service schema without changing the default deployment.

## 2026-11-17

- Migrated `access` to the V2 port-group array (`http` on port `80` with `rootUrl: ["GITLAB_EXTERNAL_URL"]`, and `ssh` on port `22` with `mappedPort: ["GITLAB_SSH_PORT"]`).
- Removed `W9_HTTP_PORT`, `W9_HTTP_PORT_SET`, `W9_SSH_PORT_SET`, `W9_URL`, `W9_URL_REPLACE`, and the invalid `hostname: "${W9_URL}"` container setting; switched to literal default port mappings (`9001:80`, `9002:22`), native `GITLAB_EXTERNAL_URL` / `GITLAB_SSH_PORT` variables, and `nginx['listen_https'] = false` so Omnibus Nginx stays on port `80` even when `GITLAB_EXTERNAL_URL` uses `https://`.

## 2026-10-27

- Updated GitLab Community Edition from `19.4.2-ce.0` to `19.5.1-ce.0`, including upstream security fixes.
- Kept the Omnibus configuration, published ports, and optional `runner` profile unchanged.

## 2026-10-13

- Updated GitLab Community Edition from `19.3.2-ce.0` to `19.4.2-ce.0`.
- The `19.3.2` to `19.4.2` path crosses no required upgrade stop; the next GitLab required stop is `19.5`.
- Kept the Omnibus config, published ports, and optional `runner` profile unchanged.

## 2026-09-10

- Updated GitLab Community Edition from `18.1.3-ce.0` to `19.3.2-ce.0` by owner request.
- Kept this as an explicit high-risk package update because GitLab official docs require stepped upgrade stops rather than a direct jump from `18.1.x` to `19.3.x`.
- Fixed current package policy drift by declaring `W9_URL_REPLACE=true` and normalizing `.env` and `docker-compose.yml` variable references.
- Aligned the Omnibus config with the published package ports so `external_url` uses `${W9_URL}` and Git SSH clone URLs use `${W9_SSH_PORT_SET}`.
- Forced the internal Omnibus nginx to `listen_port = 80` so `external_url` can carry the public host:port while the `W9_HTTP_PORT_SET:80` port mapping still resolves.
- Kept `gitlab-runner` in the package behind an optional `runner` compose profile so the default deployment stays clean while advanced users can still enable and register it manually.
- Removed the obsolete `src/after_up.sh`; the initial root password is now set explicitly through `GITLAB_OMNIBUS_CONFIG`, so the old platform hook is no longer needed.
- Simplified the optional runner to the official single-container form (image + profile + config volume + docker socket), removing the seed file and entrypoint override; the pre-registration `config.toml` log is documented in the README troubleshooting section as expected upstream behavior.
