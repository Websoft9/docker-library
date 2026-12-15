# PHP on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **PHP**.
2. In the **Access** tab, get the login URL and credentials.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. Make sure you are signed in to the PHP admin console.
2. Try a core feature.

### Change Password

1. In the [Websoft9](https://www.websoft9.com) console, open the app's **Compose** tab.
2. Update the password in `.env` and save.
3. Rebuild the app.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [PHP Docker image](https://hub.docker.com/_/php) and makes some improvements below.

<!-- W9_NOTE_START -->

<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 8.3-apache, 8.2-apache, 8.1-apache, 8.0-apache, 7.4-apache, 7.3-apache, 7.2-apache, 7.1-apache, 7.0-apache, 5.6-apache.


### Ports

| Purpose | Port |
| --- | --- |
| Web Server | 80 |


### Data Directory


Data is persisted in the `source` volume, mounted at `/var/www/html`.


### Environment Variables

For a custom image tag in a standalone deployment, override `services.php.image` in a Compose override file.

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration is overridden by mounting `./src/000-default.conf` to `/etc/apache2/sites-available/000-default.conf`.


## References

- [PHP Administrator Guide](https://support.websoft9.com/docs/php) by Websoft9

- [Docker Hub image](https://hub.docker.com/_/php)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
