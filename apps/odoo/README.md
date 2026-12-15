# Odoo on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Odoo**.
2. In the **Access** tab, open the Odoo URL. For standalone Compose, run `docker compose up -d` and open `http://localhost:9001`.
3. On a fresh instance, create the first database in the database manager and set the administrator credentials there. Sign in with that account.

<!-- W9_GUIDE_START -->
### Usage

1. Make sure you are signed in to the Odoo admin console.
2. Try a core feature.

### Change Password

Change the administrator password in Odoo. `POSTGRES_PASSWORD` in `.env` is a database connection setting, not the Odoo login password. Changing it does not rotate the PostgreSQL password in an existing volume.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Odoo Docker image](https://hub.docker.com/_/odoo) and makes some improvements below.

<!-- W9_NOTE_START -->

<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 20.0, 19.0, latest.

The `latest` tag is not guaranteed to remain valid; pin a specific version for production.


### Ports

| Purpose | Port |
| --- | --- |
| Web Console | 8069 |


### Data Directory


- `odoo_web` → `/var/lib/odoo`
- `odoo_config` → `/etc/odoo`
- `odoo_addons` → `/mnt/extra-addons`
- `postgres` → `/var/lib/postgresql/data`



### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Odoo Administrator Guide](https://support.websoft9.com/docs/odoo) by Websoft9

- [Docker Hub image](https://hub.docker.com/_/odoo)

- [Releases](https://www.odoo.com/documentation/master/administration/supported_versions.html)

- [GitHub docs](https://github.com/odoo/docker)

- [Official docs](https://www.odoo.com/documentation/master/administration/on_premise/deploy.html)

- [Official docs](https://www.odoo.com/documentation/master/administration/install.html)

- [Official docs](https://www.odoo.com/documentation/20.0/administration/on_premise/source.html)

- [Official docs](https://www.odoo.com/odoo-20-release-notes)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
