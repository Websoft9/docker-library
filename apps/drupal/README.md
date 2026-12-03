# Drupal on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Drupal**.
2. In the **Access** tab, get the login URL and credentials.

   No preset administrator credentials are shipped; create the admin account in the setup wizard.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. Select the language and installation profile in the setup wizard.
2. Enter the MySQL connection details and create the Drupal administrator account.

Changing `.env` does not rotate passwords in an initialized MySQL database. Rotate the account in MySQL and update Drupal's saved connection settings together.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Drupal Docker image](https://hub.docker.com/_/drupal) and makes some improvements below.

<!-- W9_NOTE_START -->

<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 11.4-apache, latest.

The `latest` tag is not guaranteed to remain valid; pin a specific version for production.


### Ports

| Purpose | Port |
| --- | --- |
| Web Console | 80 |


### Data Directory


- `modules` → `/var/www/html/modules`
- `profiles` → `/var/www/html/profiles`
- `themes` → `/var/www/html/themes`
- `sites` → `/var/www/html/sites`



### Environment Variables

For standalone Compose, change `MYSQL_ROOT_PASSWORD` and `MYSQL_PASSWORD` in `.env` before first startup. Run `docker compose up -d` and open `http://localhost:9001`. In the Drupal installer, use `mysql` as the database host and enter the values of `MYSQL_DATABASE`, `MYSQL_USER`, and `MYSQL_PASSWORD`.

For a rendered instance, use its database service hostname and generated application credentials. When installing against external MySQL, enter that server's connection details in the installer instead. Keep the existing database credentials, storage, and Compose project when recreating an installed site.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Drupal Administrator Guide](https://support.websoft9.com/docs/drupal) by Websoft9

- [Docker Hub image](https://hub.docker.com/_/drupal)

- [Releases](https://www.drupal.org/project/drupal/releases)

- [Official docs](https://www.drupal.org/project/drupal/releases)

- [GitHub docs](https://github.com/docker-library/docs/blob/master/drupal/README.md)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
