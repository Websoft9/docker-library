# install zulip
## When installing, it is necessary to bind the domain name, otherwise the installation will fail
## After installation, it is necessary to apply for SSL certificate from nginx

## Zulip 12.x packaging
- The package now uses `ghcr.io/zulip/zulip-server:12.2-0`.
- 11.x legacy env names like `DB_HOST` and `SSL_CERTIFICATE_GENERATION` are no longer valid in Zulip 12.x; use `SETTING_*`, `CONFIG_*`, and `CERTIFICATES`.

## First startup organization bootstrap
- The package now creates a default organization and owner account automatically on the first successful startup.
- The organization name, optional subdomain, owner full name, and owner email/password come from `ZULIP_REALM_NAME`, `ZULIP_REALM_STRING_ID`, `ZULIP_ADMIN_FULL_NAME`, `ZULIP_ADMIN_EMAIL`, and `ZULIP_ADMIN_PASSWORD`.
- These values are first-start only; changing them later does not modify an existing Zulip database.
- Keep `SETTING_FAKE_EMAIL_DOMAIN` a valid domain name: Zulip rejects an IP as the fake email domain during owner creation.
- Login is at `/login/`; the declared web entry at `/` redirects unauthenticated users there.

## Manual organization creation
```
docker exec -it container_name bash
su zulip -c /home/zulip/deployments/current/manage.py generate_realm_creation_link
```
