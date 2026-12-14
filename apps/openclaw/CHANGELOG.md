# CHANGELOG

## 2026-12-04

- Migrated to the V3 service schema without changing the default deployment.

## 2026-11-20

- Set the internal `bridge` port group (`18790`) to `public: false` per the V3 minimum-exposure policy in `docs/app-package-redesign-spec.md`. The upstream compose port mappings are left unchanged.

## 2026-11-17

- Migrated `access` to the V2 port-group array and removed deprecated `W9_*` port/URL aliases in `.env` and `docker-compose.yml`.

## 2026-09-24
- Update the OpenClaw community package from `2026.3.13-1` to `2026.9.6` (`ghcr.io/openclaw/openclaw`).
- Normalize `.env` and `docker-compose.yml` to current repository policy: braced `${VAR}` references, inline port purpose comments, and removal of inline image/docs source comments.
- Fix the `W9_LOGIN*` declaration by pairing `W9_LOGIN_USER=token` with `W9_LOGIN_PASSWORD`, and wire the Gateway token from `W9_LOGIN_PASSWORD` so the Access tab surfaces a stable token.
- Fill missing `variables.json` fields: `upstream.releases`, `upstream.docs`, `access`, `credentials`, `env`, and `help`.
- Add `tests/cases.yml` with a dedicated Gateway health-endpoint check.
- Regenerate `README.md` from the current repository template.
- Add `OPENCLAW_PUBLIC_ORIGIN` and patch `gateway.publicOrigin` plus `gateway.controlUi.allowedOrigins` during init so domain settings are package-managed and re-applied on every recreate without changing the upstream gateway entrypoint.
- Remove the retired inert `gateway.controlUi.dangerouslyDisableDeviceAuth` seed key from the packaged config.
- Let `OPENCLAW_PUBLIC_ORIGIN` override the exact external origin, and otherwise derive it from `OPENCLAW_PUBLIC_SCHEME` plus `W9_URL` so domain access can follow standard Websoft9 host metadata without hardcoding.
- Add `OPENCLAW_TRUSTED_PROXIES` and re-apply `gateway.trustedProxies` on each recreate so reverse-proxy forwarded-header attribution (`proxy_attribution_required`) can be configured without hardcoding proxy IPs.
