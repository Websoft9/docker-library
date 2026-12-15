# Rancher on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Rancher**.
2. In the **Access** tab, get the login URL and credentials.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. Read the bootstrap password from `docker compose logs rancher`.
2. Sign in to the Rancher console as `admin` and set a new password when prompted.

### Change Password

Change the administrator password in Rancher. The bootstrap password is only for initial setup.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Rancher Docker image](https://hub.docker.com/r/rancher/rancher) and makes some improvements below.

<!-- W9_NOTE_START -->

<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: v2.15.2, latest.

The `latest` tag is not guaranteed to remain valid; pin a specific version for production.


### Ports

| Purpose | Port |
| --- | --- |
| Rancher web console (HTTPS) | 443 |


### Data Directory


Data is persisted in the `rancher` volume, mounted at `/var/lib/rancher`.


### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Rancher Administrator Guide](https://support.websoft9.com/docs/rancher) by Websoft9

- [Docker Hub image](https://hub.docker.com/r/rancher/rancher)

- [Releases](https://github.com/rancher/rancher/releases)

- [Official docs](https://ranchermanager.docs.rancher.com/getting-started/installation-and-upgrade/other-installation-methods/rancher-on-a-single-node-with-docker)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
