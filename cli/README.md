# CLI

`libs` is the docker-library automation interface. Run it from the repository root or any subdirectory inside the repository.

This reference covers command behavior. For task sequencing and approval rules, use the [maintainer entry points](../README.md#maintainer-entry-points) to find the applicable Skill or release specification.

## Install

```bash
make install
```

Contentful commands require the `contentful_management` Python SDK, which `make install` installs as a base dependency.

Windows PowerShell:

```powershell
.\make.ps1 install
```

## Usage

```bash
make cli     # enter an activated shell
libs scan --selection due --json
libs app-check --app wordpress --json
```

Windows PowerShell:

```powershell
.\make.ps1 libs scan --selection due --json
.\make.ps1 libs app-check --app wordpress --json
```

Or without activating:

```bash
make libs ARGS="app-check --app wordpress --json"
```

One-off without install:

```bash
python3 -m venv .venv
.venv/bin/pip install -e cli/
.venv/bin/python -m libs scan --selection due --json
```

Windows one-off:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e cli/
.\.venv\Scripts\python.exe -m libs scan --selection due --json
```

## Commands

`app-info --json` and `app-drift --json` expose `package_images`: per-service raw Compose references and `resolved_image` defaults. Resolution is static and uses the package `.env`, not the calling shell. It supports simple variables and literal `-`/`:-` fallbacks; unresolved references return `null`. It does not apply edition, profile, or deployment selections. Existing raw image fields are unchanged.

`libs app-info --app <app> --json` includes the declared port `usage` in
`access_metadata.entries`, the automatic selection (if unambiguous) in `version.default`,
`version.version_services` listing versions that declare their own service map
(`versionServices`), and `version.version_dirs` for shared-layout groups
(`versionDirs`). Root `services` describe the root Compose. Declared service purposes appear in `service_purposes`, keyed by
Compose service name. Its `services` field still lists service names. See [V3 consumer fields](../docs/upstream-spec.md#v3-consumer-fields).

- `libs list` - list active apps
- `libs image-stats` - summarize image usage across all apps by registry: docker.io total with the Docker official vs docker.io third-party split (official % of docker.io), plus other registries; `--app <name>` for one app, `--include-archived` adds archived apps
- `libs app-info --app <name>` - show one app and its declared access, databases, lifecycle findings, and secret metadata. V3 reads service-scoped declarations. The command does not resolve credentials or prove runtime reachability.
- Complex app packages declare known bundled database information only and do not offer external databases. Missing fields or unknown managed stores do not block other known declarations; metadata does not require runtime rewiring or initialization separation. See [the database connection specification](../docs/app-database-connection-spec.md#13-复杂应用信息优先与本轮收缩).
- `libs scan` - scan configured options per distribution. JSON `option_checks` exposes each comparison and distinguishes discovered candidates from evidence-backed `version_actions`. `recommendation` reports structured status/reason/message/candidate, and `review_actions` carries assessment-only candidates. Only eligible actions or review candidates appear in the batch approval checklist.
- `libs app-check --app <name>` - run structure + policy + upstream + database declaration + secret template + access gates; legacy database objects are accepted with migration warnings during transition, but old unused access keys are rejected
- `libs app-check --app <name> --gate access` - validate [V3 service port declarations](../docs/app-package-redesign-spec.md#v3-访问声明) with the shared dictionary. Check service and port targets, endpoint roles/protocols, paths, query and bindings. Internal-scope service ports must declare `public: false` and cannot require a domain or HTTPS; internal port declarations do not require Compose `ports`/`expose` evidence, while public port declarations still do. Static port evidence is not proof of reachability or proxy support. Packages that still declare the retired V2 top-level `access` array fail validation.
- `libs app-check --app <name> --gate database-metadata` - validate declaration shape, component IDs, Compose service references and dictionary drivers; does not connect to databases
- `libs app-check --app <name> --gate secrets` - validate V3 `services.<service>.secrets[]` against the [V3 secret contract](../docs/app-package-redesign-spec.md) and its rule dictionary. This does not prove successful authentication or rotate credentials.
- `libs app-check --app <name> --gate structure`
- `libs app-check --app <name> --gate policy`
- `libs app-check --app <name> --gate upstream` - validate declared `upstream.image` and `upstream.releases` against supported parsers; documentation pages must be in `upstream.docs`
- `libs app-check --batch [--app <name> ...] --json` - run all gates, validate `versionDirs` shared layouts and root Compose bindings against a declared version, and validate rendered Compose for every declared version and distribution, including profiles. Resolution order is mapped `versionDirs` directory, own `versions/<version>/`, then root Compose and `.env`. This does not check upstream compatibility or start containers.
- `libs app-deploy --app <name> --instance-id <id> [--dist <dist>] [--version <version>]` - specify a distribution or version when the choice is ambiguous. Restart or stop a saved instance with its original selection. Direct Compose behavior is unchanged.
- `libs app-tests --app <name> --instance-id <id> --json` - check the saved deployment's Compose and exact project. Use the same target and deployment root as `app-deploy`. `--base-url` overrides only HTTP probe URLs.
- `libs app-tests --isolated --app <name> [--app <name> ...] --json` - smoke-test selected service-centric packages on a dedicated local Docker host, then clean up temporary projects. This checks startup and HTTP/TCP reachability, not app-specific functional cases. Omit `--isolated` to run the existing deployment checks for one app.
- `libs app-report --app <name>` - generate a short readiness report
- `libs app-archive --app <name> --dry-run` - preview archive actions
- `libs app-restore --app <name> --dry-run --json` - preview an archive without moving it. Inspect `restore_ready`, `blocking_gates`, and `todo`; real restore requires a V3 package that passes the static package gates. Migrate only the archive being restored, then preview again.
- `libs app-drift --app <name>` - list dependency images and compare upstream compose drift
- `libs db-refresh` - refresh the DB lifecycle snapshot from endoflife.date
- `libs maintenance-check` - validate maintenance/archive metadata against the app tree
- `libs upstream-check [--app <name>] [--json]` - validate all active app manifests against the same upstream source rules as `app-check --gate upstream`; fails when a documentation URL is used as a version source
- `libs app-new --name <name> --trademark <brand> --dry-run` - preview the V3 scaffold file list without writing files. Verify the generated example against upstream before publishing.
- `libs app-new --name <name> --trademark <brand> --upstream-releases <url> --upstream-compose <url> --upstream-env <url>` - prefill optional upstream sources used by scan, drift, and README generation
- `libs app-gen-readme --app <name> [--dist <distribution>]` - regenerate the selected deployable package's README; a distribution index is not overwritten.
- `libs catalog-pull --app <name> [--from contentful|artifact]` - read one app's commercial data into the local `metadata/.catalog/<name>.json` working copy (live Contentful by default); `--apply` writes, `--only-diff` compares only
- `libs catalog-push --app <name>` - preview seeding the local `metadata/.catalog/<name>.json` working copy into Contentful (use `--apply` to write)
  - existing entries only get derived machine fields refreshed; content fields are never rewritten unless `--overwrite` is passed
  - `--overwrite` - rewrite content fields of an existing entry (owner action)
  - `metadata/.catalog/` is gitignored; Contentful is the source of truth
- `libs catalog-update --app <name> --fields '<json>'` - preview updating fields on an existing Contentful product entry (use `--apply` to write); e.g. `--fields '{"app_store": false, "production": false}'`; camelCase aliases such as `appStore` are accepted
  - Direct `libs` invocation: single-quote the JSON and use real double quotes inside, e.g. `--fields '{"app_store": false}'`
  - `make libs ARGS="..."` wrapper: the outer double quotes need escapes, e.g. `make libs ARGS="catalog-update --app <name> --fields '{\"app_store\": false}'"`
- `libs app-acceptance` - report static checks and runtime evidence per app, distribution and version without starting containers. Current evidence must match the selection and `package_revision`. The fingerprint identifies the source package snapshot, not registry digests or deployed configuration. Top-level `ok` reports static gates, not runtime coverage.
- `libs app-evidence-record --app <name> [--dist <distribution>] --report <path>` - preview one matching result from `libs app-tests --isolated`. Add `--apply` to record observed startup, reachability and cleanup for that selection and revision. No raw logs are copied. Other selections are unchanged.
- `libs app-deploy --app <name> [--ssh-host <ip>] [--progress] [--verbose]` - deploy one app locally or remotely; `--progress` prints step headers to stderr and `--verbose` also prints raw command output
- `libs app-deploy --app <name>` - direct Compose mode for existing workflows. It uses the package's fixed V3 Compose images; `--version` overrides legacy `W9_VERSION` only.
- `libs app-deploy --app <name> --instance-id <id> [--dist <distribution>] [--version <version>] [--target local|remote]` - create a named V3 instance. Select explicitly when more than one choice is available. Existing instances reuse the saved selection, ports, and credentials; a different selection requires a new ID. Files live in `build/v3-instances/` locally or under `<deploy-root>/v3-instances/` remotely and must be protected as secrets. Remote `app-tests --instance-id` requires a matching recorded package revision. The package's declared external network, if any, must already exist.
- `libs app-deploy --app <name> --instance-id <id> --down` - stop the named instance without deleting its saved package or volumes. Re-run the same command without `--down` to start it again. This does not adopt an existing direct-mode deployment or upgrade a saved instance.
- `libs app-down --app <name> [--ssh-host <ip>] [--progress] [--json]` - tear one app down with `docker compose down -v`
- `libs appstore-sync --app <name> --ssh-host <ip> [--version <tag>] [--progress] [--verbose]` - validate declarations before remote writes, then sync `metadata/database-types.json`, `metadata/secret-rules.json`, and `metadata/access-types.json` with checksum verification and backup, followed by the app directory and optional `.catalog/<app>.json` working copy. Finally run `websoft9 appstore reload --local --json`, which records a `localOverlay` marker the next official sync replaces. Reload failure fails the command; success returns dictionary hashes and targets, `catalog_refreshed: true`, and manual rollback commands. Direct sync rejects distribution indexes; `--version` only overrides an image tag in the synced copy, is not a `versionServices` or `versionDirs` install-version selector, and leaves the repo `.env` untouched. Confirm downstream support for local reload, database declarations, secret generators, and the new access contract; syncing dictionaries does not implement those capabilities.
- `libs appstore-deploy --app <name> --ssh-host <ip> [--progress] [--verbose]` - deploy one app into a websoft9 container appstore (not implemented yet; pending the websoft9 container CLI)
- remote-aware commands suppress the routine `known hosts` add warning from ephemeral SSH targets; real stderr still passes through
- `libs proxy` - show, save, or clear the saved proxy
- `libs help` - show help, same as `libs --help`

## Make Ops

These server-side operations are exposed as `make` targets, not `libs` commands. They accept the same options through `ARGS`.

- `make dns-bind ARGS="[--domain <domain>] [--target local|remote] [--ip <ip>] [--json]"` - point the wildcard record `*.<domain>` at the remote host or `127.0.0.1`; it creates the record when missing, updates it when the value differs, and is a no-op (`action = unchanged`) when the IP already matches, so repeated runs never error; `--domain` defaults to `DNS_DOMAIN`, and `--target` defaults to `TARGET` in `.secrets/remote.env` (add `--ssh-host` to override)
  - on success it also runs `websoft9 setconfig --section domain --key wildcard_domain --value <domain>` inside the Websoft9 container to bind the platform domain; the container name comes from `CONTAINER` in `.secrets/remote.env` (default `websoft9`, override with `--container`); if the container is absent or unreachable this step is skipped silently and reported as `container_config.status = skipped`; pass `--no-container` to skip it explicitly
- `make dns-delete ARGS="[--domain <domain>] [--json]"` - delete the single wildcard record `*.<domain>` managed for the domain; errors when it is missing or ambiguous
- `make websoft9-upgrade ARGS="[--container <name>] [--tag <tag>] [--tag-var <var>] [--compose-dir <dir>] [--target local|remote] [--ssh-host <ip>] [--progress] [--verbose]"` - upgrade the Websoft9 platform container: set the image tag (default `dev`), run `docker compose pull`, then `docker compose up -d`; the compose project is discovered from the container labels unless `--compose-dir` is given

Options: `--json`, `--progress`, `--verbose`, `--plan-only`, `--selection`, `--date`, `--include-archived`, `--scope`, `--major-ahead`, `--proxy`, `-h` / `--help`.

Shared execution options:
- `--json` keeps the final payload on `stdout`
- `--progress` writes step-level progress to `stderr`
- `--verbose` writes step-level progress and raw subprocess output to `stderr`
- only long-running or execution-style commands expose `--progress` and `--verbose`

Network behavior:
- default request timeout is 15s, override with `LIBS_HTTP_TIMEOUT`
- resolution order: `--proxy` > environment variables > `cli/proxy.conf`
- a wildcard `no_proxy=*` is ignored when a proxy is present
- `make cli` and `make install` snapshot the host proxy into `cli/proxy.conf`
- `make.ps1 install` snapshots the host proxy into `cli/proxy.conf`
- manage the saved proxy with `libs proxy`, `libs proxy --set <url>`, `libs proxy --clear`
- `cli/proxy.conf` is machine-local and gitignored

Credentials:
- provider-specific token files live under `.secrets/`, for example `.secrets/contentful.env`, `.secrets/cloudflare.env`, and `.secrets/dns.env` (gitignored)
- `make connector` also writes cloud-provider credential files (`.secrets/aliyun.env`, `.secrets/aws.env`, `.secrets/azure.env`) for `alibabacloud`, `aws`, and `azure`
- each provider file stores the token directly as a standard env var, e.g. `CONTENTFUL_ACCESS_TOKEN=...`, `CLOUDFLARE_API_TOKEN=...`, or `DNS_PROVIDER=aliyun` / `DNS_KEY_ID=...` / `DNS_KEY_SECRET=...` (with an optional `DNS_DOMAIN=libs.websoft9.cn`); `DNS_PROVIDER` defaults to `aliyun`, the only DNS provider implemented today
- a command may accept a per-invocation token flag (e.g. `--token`) and an explicit provider env file path (e.g. `--env-file`) as overrides
- resolution order: command flag > explicit `--env-file` > environment variable > default provider file
- CI keeps passing secrets as environment variables from GitHub Actions secrets; it does not use `.secrets/`

Run from the repository root or a subdirectory inside it. The CLI now refuses to run outside the repository so it cannot read or write the wrong `apps/` or `metadata/` tree by accident. CLI does not depend on the publishing scripts under `ci/scripts/`.
