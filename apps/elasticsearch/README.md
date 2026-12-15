# Elasticsearch on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Elasticsearch**.
2. In the **Access** tab, get the login URL and credentials.

3. Open the login URL in a browser and sign in to confirm the app works.

<!-- W9_GUIDE_START -->
### Usage

1. Make sure you are signed in to the Elasticsearch admin console.
2. Try a core feature.

### Change Password

1. In the [Websoft9](https://www.websoft9.com) console, open the app's **Compose** tab.
2. Update the password in `.env` and save.
3. Rebuild the app.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Elasticsearch Docker image](https://hub.docker.com/_/elasticsearch) and makes some improvements below.

<!-- W9_NOTE_START -->

### Preserve HTTPS before recreating an existing container

New deployments persist generated TLS configuration in the `elasticsearch-config` volume. For an older container that does not have this mount, its TLS configuration is not in the data volume. Do not recreate it with an empty configuration volume if you need to keep its TLS identity.

1. Before removing the old container, back up the data volume using a supported Elasticsearch snapshot and copy its configuration with `docker compose cp elasticsearch:/usr/share/elasticsearch/config ./saved-config`. Store this directory securely because it contains private keys and the Elasticsearch keystore.
2. On a test copy of the instance, replace the default `elasticsearch-config` mount with `./saved-config:/usr/share/elasticsearch/config` in the `elasticsearch` service. Keep the data mount, preserve the configuration file permissions, and use the same image version for this migration.
3. Recreate the test container and verify HTTPS with the original CA, the original cluster UUID, and a known document before applying the same steps to the existing deployment. Do not remove the original container until its configuration is backed up.

If the original certificate and private key cannot be recovered, preserving the original TLS identity is not covered by this procedure. Plan a certificate and client trust migration before recreating the container.

<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Version Support

Supported versions: 9.5.5.


### Ports

| Purpose | Port |
| --- | --- |
| api | 9200 |


### Data Directory


Data is persisted in the `elasticsearch` volume, mounted at `/usr/share/elasticsearch/data`.


### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


The `elasticsearch-config` volume at `/usr/share/elasticsearch/config` retains configuration, certificates, private keys, and the keystore across container recreation. Back it up securely. Review the persisted configuration against the target image's defaults before upgrading the image, because Docker does not refresh files in a populated volume.


## References

- [Elasticsearch Administrator Guide](https://support.websoft9.com/docs/elasticsearch) by Websoft9

- [Docker Hub image](https://hub.docker.com/_/elasticsearch)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**App fails to start?**
- Check `docker compose logs`.

**Port not reachable?**
- Ensure the firewall / security group allows the port.
<!-- W9_TROUBLESHOOT_END -->
