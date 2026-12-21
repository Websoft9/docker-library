# Couchbase on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Couchbase**.
2. In the **Access** tab, get the login URL.

3. Open the Web Console, complete the Setup New Cluster wizard, and create the administrator account.

<!-- W9_GUIDE_START -->
### Usage

1. On first launch, complete the **Setup New Cluster** wizard to create the administrator account.
2. Sign in to the Couchbase Web Console and create a bucket or run a query.

### Change Password

1. Sign in to the Couchbase Web Console and change the administrator password in the security settings.
2. No preset administrator credentials are shipped by the image.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Couchbase Docker image](https://hub.docker.com/r/couchbase/server) and makes some improvements below.

<!-- W9_NOTE_START -->
The first launch starts with the Couchbase **Setup New Cluster** wizard; create the administrator account in the browser. Data is persisted in the `couchbase-data` named volume at `/opt/couchbase/var`.
<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 8.0.3.


### Ports

| Purpose | Port |
| --- | --- |
| Web Console | 8091 |


### Data Directory


Data is persisted in the `couchbase-data` volume, mounted at `/opt/couchbase/var`.


### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Couchbase Administrator Guide](https://support.websoft9.com/docs/couchbase) by Websoft9

- [Docker Hub image](https://hub.docker.com/r/couchbase/server)

- [Official docs](https://docs.couchbase.com/server/current/release-notes/relnotes.html)

- [Official docs](https://docs.couchbase.com/server/current/install/getting-started-docker.html)

- [Official docs](https://docs.couchbase.com/server/current/install/pre-install.html)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
