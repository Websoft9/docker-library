# GeoServer

- Image: `docker.osgeo.org/geoserver:3.0.2.1` (official OSGeo image with GeoServer 3.0.2).
- Web UI: `http://<host>:<published-port>/geoserver/web` (internal port `8080`, context `/geoserver`).
- Login: use the administrator account configured by `GEOSERVER_ADMIN_USER` and `GEOSERVER_ADMIN_PASSWORD`.
- Data directory: the named volume `geoserver_data` is mounted at `/opt/geoserver_data`; back it up before upgrading.
- Demo data is kept enabled (`SKIP_DEMO_DATA=false`) so the web UI and OGC services work immediately.
- Set `GEOSERVER_PUBLIC_URL` to the public origin; Compose appends `/geoserver` for `PROXY_BASE_URL`.
