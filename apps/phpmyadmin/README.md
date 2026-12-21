# phpMyAdmin on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **phpMyAdmin**.
2. In the **Access** tab, open the login URL.

3. Sign in with the target database server credentials; when the optional `db` profile is enabled, use the declared MariaDB root credentials.

<!-- W9_GUIDE_START -->
### Usage

1. Open the web console and sign in with the credentials of the target MySQL/MariaDB server. phpMyAdmin has no separate application administrator account.
2. When the optional `db` profile is enabled, use the MariaDB root credentials declared by the `db` service.

### Change Password

1. Change the password on the target database server and update its configuration or secret.
2. phpMyAdmin has no separate application password to change.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [phpMyAdmin Docker image](https://hub.docker.com/_/phpmyadmin) and makes some improvements below.

<!-- W9_NOTE_START -->
phpMyAdmin has no built-in application account. The login page accepts the target database server credentials; the optional `db` profile declares a MariaDB root credential through the internal database provider.
<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 5.2, latest.

The `latest` tag is not guaranteed to remain valid; pin a specific version for production.


### Ports

| Purpose | Port |
| --- | --- |
| Web Console | 80 |


### Data Directory


Data is kept inside the container; a named volume is recommended for persistence.


### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration is overridden by mounting `./src/config.user.inc.php` to `/etc/phpmyadmin/config.user.inc.php`.


## References

- [phpMyAdmin Administrator Guide](https://support.websoft9.com/docs/phpmyadmin) by Websoft9

- [Docker Hub image](https://hub.docker.com/_/phpmyadmin)

- [GitHub docs](https://github.com/phpmyadmin/docker)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
