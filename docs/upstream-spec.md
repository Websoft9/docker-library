# Upstream Spec

This spec defines how upstream facts are discovered for app maintenance.

## Goal

Separate:
- deterministic fact collection
- AI judgment and exception handling

Rule:
- CLI collects facts
- AI interprets facts and makes workflow decisions

## Scan Pipeline

The full update pipeline follows five layers:

1. Release index
   - read the upstream release page or git tags
   - collect known stable version numbers
  - compare against the default (first declared community version), not the highest alternate; skip prereleases and versions at or below that baseline
  - a pinned GitHub release URL with a namespaced tag, such as `releases/tag/self-hosted/v0.8.1`, restricts discovery to that series. Keep the full upstream tag for locating its release and Compose assets.
  - version parsing is generic across apps, not hardcoded per app:
    - infer shared non-version tag prefixes such as `dsh-` or `self-hosted/` from the tag set or pinned series
    - strip date/build suffixes such as `23.0-20261215` only for comparison; keep the literal tag for discovery and show the upstream-facing version separately
    - ignore floating tags such as `latest`, `main`, `master`, `stable`, `edge`, and `nightly` during comparisons
    - skip prerelease candidates for stable declarations; when the declared current version is itself a prerelease, allow matching prerelease candidates and display them
    - when only date/build tags exist, select the latest build; when a formal and a date/build tag represent the same version, prefer the formal tag
    - keep exact patch tags for discovery ordering; when presenting a recommendation candidate/tag, prefer an upstream two-part alias (for example `12.0-apache` or `7.2`) when it exists for the same variant and channel; otherwise keep the exact version

2. Image verification
   - for each candidate from the release index, verify the image registry has a matching tag
   - candidates are tried from highest to lowest, so a slightly lower image tag wins when the newest has no image yet
   - keep the configured tag literal for reports and discovery (`v`, `.x`, `-lts`, `-core`, etc.); normalization is only for numeric comparisons
  - among newer stable tags, prefer the same variant tokens before version freshness, then partial token overlap, then other variants as fallback; plain tags prefer plain successors. Within a similarity tier, sort by numeric version without preferring a lower `x.y` alias over a newer exact patch.
   - image-only channels such as `-lts`/`-core` are discovered from the registry rather than replaced by a plain release-index version; Docker Hub also queries the existing suffix so busy unrelated tags do not hide that channel
  - scans return up to three stable newer candidates, reserving slots for both the default minor line and other lines when available. Already-declared options are excluded from recommendations. `version_baseline` identifies the default used, `maintenance_candidate` and `cross_line_candidate` identify the two directions, and `latest_version` remains the first recommendation in `latest_candidates`.
  - a newer patch under a current `x.y` image tag is still an update candidate. `current_tag_coverage: unverified` means the scan has not compared registry digests and cannot tell whether the current tag already resolves to that patch.

3. Structure layer
   - list all dependency images from the local `docker-compose.yml`
   - when `upstream.compose.compose` is declared, diff normalized compose structure
   - emit `compose-drift` facts: services, images, ports, volumes, depends_on, healthcheck, command

4. Research layer
   - AI reads official docs, release notes, and the official compose file
   - produces a change plan: which files to update and whether new pieces must be added

5. Decision layer
   - classify the change as patch, minor, major, or security
   - apply maintenance policy to choose `auto-update`, `review-first`, `defer`, or `skip`
   - owner confirms the final direction

New app flow reuses layers 3-5 and starts from the repository template.

## Source Types

CLI-first source types (inferred from URL patterns, no manual `type` field):
- `dockerhub-tags` - `hub.docker.com/...`
- `ghcr-tags` - `ghcr.io/...`
- `ecr-public` - `gallery.ecr.aws/...` or `public.ecr.aws/...`
- `registry-v2-tags` - Docker Registry HTTP API V2 / OCI-compatible registry URLs, including registry image references such as `registry.example.com/group/app`
- `github-releases` - `github.com/.../releases`
- `github-tags` - `github.com/org/repo` (tags are the default GitHub source; no `/tags` suffix needed)
- `raw-compose` - compose files referenced by `upstream.compose.compose`
- `raw-env` - env files referenced by `upstream.compose.env`

AI-only sources:
- any URL listed under `upstream.docs` or found during research
- `human-readme`, `human-doc-page`, `dynamic-web-page`, `login-required-page` remain valid labels for documentation purposes only

Fallback rule:
- if CLI cannot parse a declared source, return `source-error`
- AI may then research and propose a corrected source
- `github-releases` falls back to `github-tags` when the repo publishes no releases
- `github-dirs` reads version directories from an upstream GitHub tree. Directory results are `unverified` and never selectable without separate image evidence; an empty result does not prove that the installed version is current.
- GitHub release/tag URLs used as the primary version source are read directly; a separate registry verification is only possible when `upstream.image` points to a supported image registry

## Network Failure Diagnosis

- Distinguish DNS resolution, connection, TLS, HTTP/authentication, and response-parsing failures. Record the source URL, runner environment, failure stage, and HTTP status when available.
- In Copilot Cloud, DNS or connection failures may be caused by the runner's outbound firewall or hostname allowlist. Check whether the upstream registry hostname is allowed; if it is missing, add that hostname to the applicable allowlist and retry from the same runner.
- A DNS failure alone does not prove an allowlist block or an invalid upstream URL. If the policy cannot be checked or the retry cannot confirm access, report the source as unavailable with the suspected environment limitation; do not interpret it as no update.
- HTTP responses such as `401` or `403` are not DNS failures. Preserve the status and registry authentication challenge so that authentication or authorization issues can be diagnosed separately.

## Scan Outputs

The CLI keeps discovery (`latest_version`, `latest_candidates`) separate from the structured `recommendation` and actions (`version_actions`, `review_actions`). A newer tag is a candidate, not an approval option. The full `configured_versions` baseline is retained on non-plan scans; hiding `latest` in the review does not change it.

`recommendation` reports `status`, `reason`, `message`, `next_step`, and `candidate`:

- `action-available`: evidence-backed `version_actions` exist for approval
- `candidate-review-required`: newer candidates need assessment; `review_actions` provides selectable assessment tasks
- `unverified`: the upstream comparison cannot be trusted (for example directories-only sources or an invalid declared version)
- `source-error`: an upstream fetch failed
- `not-released`: the package is disabled for release
- `up-to-date`: no candidate or action was found

Reason codes include `prerelease-candidate`, `no-release-notes-source`, `cross-line-candidate`, `no-qualifying-fix`, `invalid-declared-version`, `upstream-dirs-only`, `fetch-failed`, `not-released`, and `up-to-date`. `review_actions` creates assessment-only child tasks from the scan review checklist; they never approve a package version change.

Scan every comparable declared option within each released distribution. Identical source requests are shared within that scan. `option_checks` preserves each comparison; partial source or comparison failures do not mean the package is up to date. The automatic patch recommender for Docker Hub and GitHub Releases requires exact release notes identifying a qualifying fix and verification of the exact image tag. Floating aliases and cross-line discoveries are informational unless an explicit version-selection policy and supporting evidence allow an action.

PostgreSQL uses `strategy: maintained-lines` and the official `postgresql-lifecycle` source. The policy can name one compatibility line (`17` at present). The scanner proposes adding it only if supported and no other non-floating option is already present after the default. Other supported lines remain visible without becoming add proposals. Explicit upstream end of support can produce a retirement; absent or failed source data cannot. Routine pinned patch releases from the lifecycle index are not enough evidence for a recommendation.

The scan reports each proposed action with its evidence source and applicable current and target options:

- `upgrade-line` updates an outdated pinned option within its own maintenance line. A floating line alias is not replaced merely because a new patch was published.
- `add-option` adds an eligible install option without changing the default.
- `remove-option` retires an explicitly unsupported option from future installs only. When it is the default, the action requires a replacement first.
- Switching the install default is a separate explicit decision, never an implicit result of the scan. Existing instances and migrations are out of scope for all of these actions.

Targets are checked against the exact image tag. `verified` means the tag exists, not that it can deploy; `unconfirmed` is not publishable evidence. A failed lifecycle lookup yields no retirement recommendations. Approve eligible actions through the [version action checklist](ai-sdlc/07-issue-contracts.md#maintenance-scan-review); the legacy approval command cannot dispatch them. Manual requests use the same action semantics without requiring a scheduled scan.

CLI may emit:
- `version-change`
- `compose-drift`
- `config-drift`
- `source-error`

AI consumes these outputs and decides:
- `auto-update`
- `review-first`
- `defer`
- `skip`

## Official Compose Baseline and Credential Bootstrap

- When upstream publishes an official Compose example or deployment-specific Compose instructions (including docs that embed a Compose sample), use that version's official files and variables as the runtime baseline. Record each material package deviation and its reason, such as pinned image tags, preserved service/volume names, V3 `.env` secret injection, package healthchecks, or consumer port publishing.
- If upstream authentication requires initial credentials or an admin token and has no interactive setup, preseed per-instance values with V3 `services.<service>.secrets` and declare matching endpoint `credentials`. Do not commit static tokens or leave an auth-protected endpoint without a credential declaration or an explicit interactive-setup note.
- When upstream expects a credential file (for example an offline admin token file), keep the generated value in `.env`/V3 secrets and use an app-local `src/` startup script to write a mode-`0600` file before exec'ing the image entrypoint. Document first-start-only initialization, existing-volume behavior, and any token rotation procedure.

## Minimal Upstream Descriptor

Role-based keys, no type fields. CLI infers the source type from URL patterns:

- `image`: image registry tag source (Docker Hub, GHCR, ...) - discover/verify
- `releases`: upstream project version list (GitHub releases/tags) - optional, enables the verified rollback ladder
- `compose.compose`: official compose file - enables compose drift
- `compose.env`: official env example file - enables config drift
- `docs`: URLs for AI research only, any page

Recommended new-app usage:

- always declare `upstream.image`
- add `releases` when the project publishes a reliable upstream release or tag list separate from the image registry, or when the extra source improves candidate verification and rollback confidence
- add `compose.compose` when upstream publishes an official compose file that is relevant to this package's topology comparison
- add `compose.env` when upstream publishes an official env example or config sample that is useful for config drift checks
- omit `releases`, `compose.compose`, or `compose.env` when the source does not exist, is unstable, or has not been verified yet; do not write empty placeholders
- keep `docs` for the human/AI research pages that explain install, upgrade, requirements, or architecture

Migration rule:
- `upstream.image` is the single version source; apps must declare it
- old keys `version_from`, `version_source`, `release_index`, `compose_source`, `config_source`, `ai_reference_sources` are no longer read and must not be written
- run `libs app-check --app <app> --gate upstream` for one package or `libs upstream-check --json` for all active manifests to verify that declared `upstream.image` and `upstream.releases` URLs map to supported parsers; documentation pages belong under `upstream.docs`

For image-driven apps:

```json
{
  "upstream": {
    "image": "https://hub.docker.com/_/wordpress",
    "docs": [
      "https://github.com/docker-library/wordpress",
      "https://www.wordpress.org/docs/user_guide/en/install-requirements.html"
    ]
  }
}
```

For compose-driven apps:

```json
{
  "upstream": {
    "image": "https://hub.docker.com/r/example/project",
    "releases": "https://github.com/example/project",
    "compose": {
      "compose": "https://raw.githubusercontent.com/example/project/main/docker-compose.yml",
      "env": "https://raw.githubusercontent.com/example/project/main/.env.example"
    },
    "docs": [
      "https://github.com/example/project"
    ]
  }
}
```

For image-driven apps with a project version list (verified rollback ladder):

```json
{
  "upstream": {
    "image": "https://hub.docker.com/_/wordpress",
    "releases": "https://github.com/WordPress/wordpress-develop",
    "compose": {},
    "docs": [
      "https://github.com/docker-library/wordpress",
      "https://www.wordpress.org/docs/user_guide/en/install-requirements.html"
    ]
  }
}
```

Release index rule:
- when `releases` exists, it provides the list of known upstream versions
- CLI takes the top stable versions above the current version
- each candidate is verified against `image` before reporting
- unverified versions are not reported as image updates
- when a stable `x.x` image tag exists above the current version, it wins over patch tags

Rollback ladder:
1. verify candidates against `upstream.image`
2. fall back to `source-error` when the primary source fails
3. AI may then research and propose a corrected source

Rules:
- `url` must point to a stable upstream source
- CLI only handles declared source types
- registry URLs may use the registry's web URL or its image reference; OCI-compatible registries are queried through the standard `/v2/<repository>/tags/list` endpoint, with bearer-token challenges handled from the registry response
- version matching uses the configured current tag to retain meaningful prefixes and variants, so tags such as `pg18-trixie` and `stable-11248` can be compared without treating arbitrary label numbers as versions
- AI does not replace declared deterministic scan paths in normal operation

## Drift Boundaries

`compose-drift` covers:
- services
- images
- ports
- volumes
- depends_on
- healthcheck
- command or entrypoint

`config-drift` covers:
- env keys
- default values
- required variables
- URL or login related config

Public address settings use native variables declared in `variables.json.access`. Default
templates must not rely on the consumer substituting legacy URL or port aliases.

## AI Fallback Boundary

When `libs app-drift` runs:
- use `dependency_images` for raw Compose image references and `package_images` for per-service package defaults. `resolved_image: null` means the static resolver could not establish the default; do not guess a tag from the raw expression. Package defaults do not include deployment overrides, edition selection, or profile filtering.
- trust `compose_drift` when status is `ok`
- trust `config_drift` when status is `ok`

When `compose_drift.status` or `config_drift.status` is:
- `not-declared`: AI may read official docs or propose a better upstream source
- `source-error`: AI may retry source discovery or propose a corrected source

AI SHOULD NOT redo the local dependency inventory or local compose parsing that CLI already produced.

## DB Lifecycle

Embedded database versions are decided from three layers:

1. Official release notes or vendor documentation - the vendor-tested minimum and upper bound. Service `providers` and `bindings` describe connection behavior, not version compatibility.
2. `metadata/db-lifecycle.json` - engine-level lifecycle facts (track and EOL per version), shared by all apps. Refreshed by `libs db-refresh` from the endoflife.date API; the read path treats snapshots older than 45 days as stale. Data changes are reviewed by PR like any data change.
3. Registry tags - tag availability, fetched by the CLI at assessment time (existing `dockerhub-tags` parser).

Schema of `metadata/db-lifecycle.json`:

```json
{
  "version": 1,
  "updated_at": "2026-08-20",
  "engines": {
    "mysql": {
      "source": "https://endoflife.date/api/mysql.json",
      "tracks": [
        { "version": "8.4", "track": "lts", "eol": "2032-04-30" },
        { "version": "9.7", "track": "lts", "eol": "2034-04-21" },
        { "version": "8.0", "track": "lts", "eol": "2026-04-30" }
      ]
    }
  }
}
```

- `track`: `lts` | `innovation` | `short-term` | `stable` (engine semantics; from vendor policy)
- `eol`: ISO date or null when open-ended (`false` from endoflife.date normalizes to null; `true` marks already-EOL cycles and is filtered out)
- keep rule: alive versions, plus recently EOL'd LTS versions (current or previous calendar year) for decision rationale

Decision rule:

- candidates = available tags ∩ (>= vendor-tested minimum from official docs) ∩ alive in db-lifecycle
- LTS/stabled tracks rank above innovation/short-term
- untested majors above the vendor's documented/tested upper bound are not eligible (AI judgment from prose docs)
- record the chosen version and official references in the assessment, independently of connection declarations
- implementation rule: when the current bundled track is EOL and the vendor supports a newer alive LTS, update the Compose dependency image or its native tag input in the same app update; run `libs app-check --app <app> --gate database` and record the change in `CHANGELOG.md`

Division of labor:

- CLI: resolved bundled database images (`libs app-info` and `libs app-drift`), lifecycle table, registry tags
- AI: vendor-tested minimum and upper bound from official docs, final pick, recording the verified result in the assessment

## Design Rule

Do not ask CLI to understand arbitrary webpages.

Do not ask AI to perform routine deterministic scanning when a stable source type exists.

## Runtime Credential Metadata

Active V3 packages declare credentials on port endpoints and use service-level `secrets` for generated inputs. See [the V3 package contract](app-package-redesign-spec.md). The examples below document historical formats for archive readers only.

Some apps generate an initial username, password, or token at first startup instead of taking it from `.env`,
or use separate credentials for first-time initialization (`initial`) and steady-state sign-in (`login`).
For these cases, app packages may declare machine-readable credential sources in `variables.json`.

Single-stage shorthand shape:

```json
{
  "credentials": {
    "username": {
      "source": "inline",
      "value": "admin"
    },
    "password": {
      "source": "container-file",
      "path": "/var/jenkins_home/secrets/initialAdminPassword"
    }
  }
}
```

Two-stage shape (`initial` + `login`):

```json
{
  "credentials": {
    "initial": {
      "username": {
        "source": "inline",
        "value": "admin"
      },
      "password": {
        "source": "container-log",
        "match": "regex",
        "pattern": "username 'admin' and password '([^']+)'",
        "group": 1
      }
    },
    "login": {
      "username": {
        "source": "inline",
        "value": "admin"
      },
      "password": {
        "source": "container-env",
        "name": "W9_LOGIN_PASSWORD"
      }
    }
  }
}
```

Rules:

- fixed slots are `username`, `password`, and `token`
- slots may be declared directly under `credentials.<slot>` (single-stage shorthand) or grouped by stage
  under `credentials.initial.<slot>` (one-time bootstrap/setup credentials) and `credentials.login.<slot>`
  (steady-state login credentials)
- `inline` means the credential value is stored directly in `variables.json`; use it mainly for fixed,
  non-sensitive values such as `username`
- `container-env` means the credential value is read from the target container runtime environment by `name`
- `container-file` means the password is stored in a file inside the target container; consumers should
  read `path` in a read-only way and must not assume `cat`, `sh`, or other specific user-space tools exist
- `container-log` means the consumer reads `docker logs <W9_ID>` output and extracts the password by
  `pattern`; `match=regex` with a capture `group` is allowed when a plain substring is not enough
- `container-cli` means the consumer runs a read-only in-container CLI command expressed as `argv`
  without shell wrapping; use this only when the app exposes an official credential-printing command
- `format=json` with `jsonPath` and `format=env` with `key` may be used for structured outputs
- keep this metadata declarative; do not store full shell commands in `variables.json`
- prefer `credentials.<slot>` (or `credentials.initial.<slot>` / `credentials.login.<slot>`) over the
  legacy `W9_LOGIN_GET_PASSWORD` or `W9_LOGIN_GET_TOKEN` when a touched app needs this behavior

## Access Metadata

`variables.json` access metadata declares how a user reaches the app. It records static
facts only: which entries exist, which Compose service and container port each targets,
and which wire protocol it speaks. It does not record hosts, domains, certificates,
reachability, or proxy capability.

For current packages, declare verified port groups under `services.<service>.ports[]` and
run `libs app-check --app <app> --gate access`. Follow the [V3 access declaration](app-package-redesign-spec.md#v3-访问声明)
for the exact structure, native bindings and publishing rules. The library does not infer port
groups or implement the downstream instance resolver.

`scope: internal` services may declare optional internal port mappings with `public: false`;
those ports cannot require a domain or HTTPS and do not require the package Compose to add
`ports` or `expose`. Keep databases on `database-types.json`, and do not declare ports for
one-shot, worker, migration, cache-only or gateway-only backend services.

### V3 Consumer Fields

| Package field | Consumer meaning |
| --- | --- |
| `services.<service>.purpose` | Optional primary responsibility of the Compose service, even if it declares no ports. An internal database `provider` can already identify that responsibility; consumers must allow `purpose` to be absent. |
| `services.<service>.ports[].usage` | Required description of the whole listener, including ports without `endpoints`. It is not a protocol or an endpoint role. |
| `services.<service>.ports[].endpoints[].roles` | Classification of each logical entry. Several entries on the same port can have different roles and share one `usage`. |

For example, the Graylog package declares the following fields (excerpt):

```json
{
  "services": {
    "graylog": {
      "purpose": "log-management",
      "ports": [
        {
          "port": 9000,
          "public": true,
          "usage": "web-access",
          "endpoints": [
            {"roles": ["dashboard"], "scheme": "http", "path": "/"},
            {"roles": ["api"], "scheme": "http", "path": "/api/"}
          ]
        }
      ]
    },
    "datanode": {"purpose": "search"}
  }
}
```

`purpose` and `usage` are descriptive only. Do not use them to identify a port group,
decide host publishing or domain binding, configure proxies or probes, or infer reachability.
The package service key, container port and transport identify a port group.

`libs app-info --app <app> --json` returns `usage` on the port entries in
`access_metadata.entries` and declared `purpose` values in `service_purposes`, keyed by
Compose service name. The `services` field remains a list of names. `service_purposes`
includes declared purposes for services without ports and omits services with no declared
purpose.

`libs app-check --app <app> --gate access` checks the current package declaration;
`app-info` and reports expose the resulting `access_metadata`. Static validation is not
evidence of a live listener or a reachable endpoint.
