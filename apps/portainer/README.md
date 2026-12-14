# Portainer on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Portainer**.
2. In the **Access** tab, get the login URL and credentials.

   No preset administrator credentials are shipped; create the admin account in the setup wizard.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. If setup requests a one-time token, read it from the Portainer container logs and enter it in the setup wizard.
2. Create the first administrator, then sign in and open the local Docker environment.

### Change Password

Use the signed-in account's settings in Portainer to change the password. Portainer stores the account in its data volume; it is not configured in `.env`.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Portainer Docker image](https://hub.docker.com/r/portainer/portainer-ce) and makes some improvements below.

<!-- W9_NOTE_START -->

<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 2.45.1, latest.

The `latest` tag is not guaranteed to remain valid; pin a specific version for production.


### Ports

| Purpose | Port |
| --- | --- |
| Portainer web UI and REST API | 9000 |


### Data Directory


- `portainer` → `/data`
- `/var/run/docker.sock` → `/var/run/docker.sock`



### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Portainer Administrator Guide](https://support.websoft9.com/docs/portainer) by Websoft9

- [Docker Hub image](https://hub.docker.com/r/portainer/portainer-ce)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
