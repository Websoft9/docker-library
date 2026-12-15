# Typesense on Docker

## Quick Start

### Deploy Verification

1. In the [Websoft9](https://www.websoft9.com) console, open **My Apps** and select **Typesense**.
2. In the **Access** tab, get the API URL and API key.
3. Request `/health` at the API URL and confirm it returns `{"ok":true}`.

<!-- W9_GUIDE_START -->
### Usage

Typesense is an HTTP search API server; it has no browser console. In the Websoft9 console, open **My Apps → Typesense → Access** to get the API URL (`http://<host>:8109`).

1. Check the server: `curl http://<host>:8109/health` → `{"ok":true}`.
2. Send the API key from `.env` (`W9_LOGIN_API_KEY`) as the `X-TYPESENSE-API-KEY` header on every other request.

Example: create a collection and search it:

```bash
export TYPESENSE_API_KEY=<W9_LOGIN_API_KEY>
curl -X POST "http://<host>:8109/collections" \
  -H "X-TYPESENSE-API-KEY: ${TYPESENSE_API_KEY}" \
  -H "Content-Type: application/json" \
  -d '{"name":"books","fields":[{"name":"title","type":"string"}]}'
```

### Change API Key

1. In the Websoft9 console, open the app's **Compose** tab.
2. Update `W9_LOGIN_API_KEY` in `.env` and save.
3. Rebuild the app and update any API clients that use the old key.
<!-- W9_GUIDE_END -->

## Configuration Reference

Websoft9 packages this app from the official [Typesense Docker image](https://hub.docker.com/r/typesense/typesense) and makes some improvements below.

<!-- W9_NOTE_START -->
- Typesense is an HTTP API server; there is no browser admin UI. Authenticate API calls with the `X-TYPESENSE-API-KEY` header set to `W9_LOGIN_API_KEY`.
- `W9_LOGIN_API_KEY` is the admin API key.
- Data is persisted in the `typesense` volume (`/data`).
<!-- W9_NOTE_END -->

Apps run as containers; rebuild after any configuration change.

### Optional DocSearch

The default deployment does not crawl any site. To index your documentation, configure and run a separate job using the [upstream DocSearch guide](https://typesense.org/docs/guide/docsearch.html). Set the collection name, start URLs, and selectors for your site and point the scraper at your Typesense API.

When upgrading an existing installation, keep the Typesense data volume; existing collections and aliases are not removed. Stop and remove the old scraper container after the upgrade (for a dedicated Compose project, `docker compose up -d --remove-orphans` does this without removing the data volume). If you still use the `websoft9` index, save the old scraper configuration before upgrading and run it separately to keep that index up to date.

### Version Support

Supported versions: 30.2.


### Ports

| Purpose | Port |
| --- | --- |
| Typesense HTTP API | 8108 |


### Data Directory


Data is persisted in the `typesense` volume, mounted at `/data`.


### Environment Variables

Environment variables are defined in the app's `.env` file; see the reference section at the end of `.env` for supported variables.


### Configuration Files


Configuration files live inside the image; mount a single file read-only to override, and never replace the whole directory.


## References

- [Typesense Administrator Guide](https://support.websoft9.com/docs/typesense) by Websoft9

- [Docker Hub image](https://hub.docker.com/r/typesense/typesense)


<!-- W9_TROUBLESHOOT_START -->
## Troubleshooting

**`/health` returns `{"ok":true}` but API calls return 401?**
- Send the `X-TYPESENSE-API-KEY` header with the value of `W9_LOGIN_API_KEY` from `.env`.

**Port not reachable?**
- Confirm the published API port is free and allowed by the firewall or security group.

**Upgrading an existing 29.x instance?**
- v30 auto-migrates synonyms, overrides and analytics rules; take a snapshot before upgrading.
<!-- W9_TROUBLESHOOT_END -->
