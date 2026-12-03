# Jitsi on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Jitsi**.
2. In the **Access** tab, get the login URL and credentials.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. Bind an HTTPS domain in Websoft9. For standalone `docker compose up -d`, set `PUBLIC_URL=https://<your-domain>:9443` in the package environment file and use a certificate trusted by meeting participants.
2. Open the Access URL in a browser, start a meeting, and share the room link.
3. Sign in with the generated passwords only if authentication (`ENABLE_AUTH`) is enabled.

> Due to functional limitations, HTTPS must be used and Domain name must be bound, IP address cannot be accessed

### Notes

- HTTPS is required, and Jitsi cannot be reached by bare IP; use a real domain and a valid or self-signed certificate.
- Set `JVB_ADVERTISE_IPS` to an address meeting participants can reach, especially behind NAT. The HTTPS reverse proxy does not carry media traffic.
- Open UDP `${JVB_PORT}` (default 10000) in the firewall/security group. If it changes, update the firewall and any NAT forwarding to match.
- For standalone deployments, replace the template component passwords before deploying. For an existing installation, keep the same component passwords when recreating the services.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Jitsi Docker image](https://ghcr.io/jitsi/web) and makes some improvements below.

<!-- W9_NOTE_START -->

<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: stable-11248.


### Ports

| Purpose | Port |
| --- | --- |
| Web Console (HTTPS) | 9443 (host), 8443 (container) |
| JVB media (UDP) | 10000/udp |


### Data Directory


- `web_config` → `/config:Z`
- `web_crontabs` → `/var/spool/cron/crontabs:Z`
- `web_transcripts` → `/usr/share/jitsi-meet/transcripts:Z`
- `prosody_config` → `/config:Z`
- `prosody_plugins_custom` → `/prosody-plugins-custom:Z`
- `jicofo_config` → `/config:Z`
- `jvb_config` → `/config:Z`



### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Jitsi Administrator Guide](https://support.websoft9.com/docs/jitsi) by Websoft9

- [GHCR image](https://ghcr.io/jitsi/web)

- [Releases](https://github.com/jitsi/docker-jitsi-meet/releases)

- [Official compose](https://github.com/jitsi/docker-jitsi-meet/blob/stable-11248/docker-compose.yml)

- [Official env example](https://github.com/jitsi/docker-jitsi-meet/blob/stable-11248/env.example)

- [Official docs](https://jitsi.github.io/handbook/docs/devops-guide/devops-guide-docker)

- [GitHub docs](https://github.com/jitsi/docker-jitsi-meet)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
