# Gitlab on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Gitlab**.
2. In the **Access** tab, get the login URL and credentials.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. Open GitLab from the published web port and sign in as `root`.
2. Set `GITLAB_EXTERNAL_URL` in `.env` to the full external URL (`http://...` or `https://...`) users open in their browser so GitLab generates accurate web links and HTTP clone URLs.
3. Use the published SSH port for Git over SSH (`GITLAB_SSH_PORT` in `.env`, mapped to port `22` inside the container).
4. This package does not start GitLab Runner by default. Start it only when needed with `docker compose --profile runner up -d`, then register it against your GitLab instance.

### Change Password

1. Sign in to GitLab as an administrator and change the password in the web UI, or run `docker exec -it gitlab gitlab-rake "gitlab:password:reset[root]"`.
2. Do not rely on changing `.env` after deployment; the initial root password only applies on first startup with an empty data volume.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Gitlab Docker image](https://hub.docker.com/r/gitlab/gitlab-ce) and makes some improvements below.

<!-- W9_NOTE_START -->
This package uses the official single-container GitLab Docker deployment and keeps PostgreSQL inside the GitLab Omnibus container.

GitLab official upgrade guidance requires stepped upgrade stops across `18.2`, `18.5`, `18.8`, `18.11`, and `19.2` before later `19.x` versions; `19.5` is the next required stop. This package tracks `19.5.1-ce.0`, the latest patch for that stop.

For browser access and generated clone URLs to stay accurate, keep `GITLAB_EXTERNAL_URL` and `GITLAB_SSH_PORT` aligned with the externally reachable URL and mapped SSH port; internal Omnibus Nginx stays on plaintext port `80` (`nginx['listen_https'] = false`) so an external TLS gateway can terminate HTTPS cleanly.

GitLab Runner is kept behind an optional compose profile and follows the official single-container pattern: one runner container plus a persistent configuration volume. It is not started by default. Because `config.toml` is created by `gitlab-runner register` rather than by the runner's first start, the container logs `Failed to load config ... config.toml` until it is registered; this is expected upstream behavior and stops after registration.
<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 19.5.1-ce.0, latest.

The `latest` tag is not guaranteed to remain valid; pin a specific version for production.


### Ports

| Purpose | Port |
| --- | --- |
| Web Console | 80 |
| Git SSH | 22 |


### Data Directory


- `gitlab_config` → `/etc/gitlab`
- `gitlab_logs` → `/var/log/gitlab`
- `gitlab_data` → `/var/opt/gitlab`
- `gitlab_runner` → `/etc/gitlab-runner`
- `/var/run/docker.sock` → `/var/run/docker.sock`



### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


Note: `GITLAB_ROOT_PASSWORD` take effect on first startup only; changing them after deployment may not take effect until the app is re-initialized.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Gitlab Administrator Guide](https://support.websoft9.com/docs/gitlab) by Websoft9

- [Docker Hub image](https://hub.docker.com/r/gitlab/gitlab-ce)

- [Releases](https://github.com/gitlabhq/gitlabhq/tags)

- [Official docs](https://docs.gitlab.com/install/docker/installation)

- [Official docs](https://docs.gitlab.com/update/upgrade_paths)

- [Official docs](https://docs.gitlab.com/runner/install/docker)

- [Official docs](https://docs.gitlab.com/update/versions/gitlab_19_changes)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs` and wait for the Omnibus initialization to finish; GitLab can take several minutes on first boot, and the web port can briefly return `502` before Rails is fully ready.

**Git clone URLs show the wrong host or port?**
- Make sure `GITLAB_EXTERNAL_URL` matches the actual browser URL and `GITLAB_SSH_PORT` matches the published host SSH port.

**Forgot the root password?**
- Reset it from inside the container with `gitlab-rake "gitlab:password:reset[root]"`; changing `GITLAB_ROOT_PASSWORD` in `.env` does not reset an existing installation.

**GitLab Runner keeps logging `Failed to load config ... /etc/gitlab-runner/config.toml`?**
- This is expected until the runner is registered. The `config.toml` file is created by `gitlab-runner register`, not by the runner's first start, so an unregistered runner logs this error in a loop without exiting.
- Register it with `docker exec -it <runner-container> gitlab-runner register`, then restart the runner container; the error stops and the configuration persists in the `gitlab_runner` volume.
<!-- W9_TROUBLESHOOT_END -->
