---
name: new-app
description: Use when the user wants to add one new application package, create a new app from official deployment docs, or asks for a new app implementation workflow. Trigger phrases: new app, create app package, add app, 新应用, 新增应用.
---

# New App

Create one new repository app package from official upstream deployment references.

Preserve upstream Compose and environment configuration where possible. Change only what is needed for a runnable package and the repository contract; do not add interpolation guards or rewrite upstream variables just for consistency. See `docs/app-package-redesign-spec.md`.

This skill follows `docs/ai-sdlc/04-new-app-pipeline.md`, `docs/ai-sdlc/05-quality-gates.md`, and `docs/ai-sdlc/06-test-report-format.md`.

Supporting files in this skill:

- `checklist.md`
- `prompt-fragments.md`
- `report-template.md`

## Inputs

Access follows the V3 access section of `docs/app-package-redesign-spec.md` and `metadata/access-types.json`. Verify the scaffold's example against the default version and its enabled services; update public Compose port mappings and `services.<service>.ports[]` together. Optional internal service ports use `scope: internal`, `public: false`, no domain/HTTPS requirement, and do not require changing upstream Compose `ports`/`expose`. Confirm no network entry before omitting port groups. Run `libs app-check --app <app> --gate access`. Do not infer entries from legacy URL helpers or claim live/proxy support from static metadata.

### Service and port naming

- **Service `purpose`:** Name the service's primary responsibility in this application, using the upstream architecture or deployment documentation for the selected version. For example, Graylog Server has `log-management` and its Data Node has `search`, even though the Data Node declares no ports. Do not copy the service or image name as a substitute for evidence. Do not duplicate a database responsibility already established by an internal `provider` or invent a value when the responsibility cannot be verified.
- **Port `usage`:** Give every declared port a usage, even when it has `endpoints`. Start with the upstream port table or deployment guide; if it does not name the use, check the upstream feature documentation or protocol specification and confirm which listener the package uses. Name what the whole listener provides, not a route or one endpoint role. For example, use `syslog` for a Syslog input. Graylog's `Web interface/API` can be written `web-interface-api` when both uses share the listener; do not use it for an API-only listener. Neither the port number, transport, endpoint roles, nor an import placeholder establishes usage.
- **Identifier format:** Use a short English noun or noun phrase in lowercase kebab-case, starting with a letter and at most 64 characters. Reuse an existing identifier at the same layer only if its meaning matches. Otherwise normalize the verified upstream term; keep established acronyms and protocol names, and avoid synonyms, brand prefixes without a disambiguation need, and redundant suffixes such as `-service` or `-port`. Keep identifiers stable unless the documented responsibility or usage changes. Replace unverified scaffold defaults and `unclassified` import placeholders before delivery. No separate vocabulary or allowlist is required.

### Database and secrets

Database declarations follow `docs/app-package-redesign-spec.md` and `metadata/database-types.json`: declare verified providers and native bindings on the relevant services, using real Compose service names for internal providers. Run `libs app-check --app <app> --gate database-metadata` as well as deployment validation.
Declare pre-startup secrets as `{ "name": "NATIVE_KEY", "generator": "<rule>" }` in `services.<service>.secrets[]` using `metadata/secret-rules.json`. Verify format constraints upstream and run `libs app-check --app <app> --gate secrets`. Passing the gate is not authenticated runtime evidence.

- app name (required)
- trademark (required)
- official references (required): at least one URL for the project repository, image registry, or install docs

If any required input is missing, stop and ask the user for it before researching or scaffolding. Never guess the trademark and never research without at least one official reference URL.

## Steps

1. Load the libs CLI venv first: run `make install` if `.venv/` does not exist, then run `.venv/bin/libs list --include-archived --json`. Get the most complete app list (active + archived + internal). If `<app>` is in the list, stop immediately and report its key attributes (status, scope, cadence, update_policy). Then route: active/frozen → `app-update` skill; archived → `restore-app` skill (`.venv/bin/libs app-restore`); or ask the user to provide a different app name / terminate. Do not create, modify, or overwrite anything.
2. Read the issue requirements and official upstream docs.
3. Read `docs/code_owner.md`, `docs/app-package-redesign-spec.md`, and the machine template under `metadata/templates/new-app/`.
4. Research the real image and version from upstream sources.
5. Scaffold the package skeleton with `.venv/bin/libs app-new --name <app> --trademark <brand> --json` plus `--version <x.x>` and `--repo <image>` when the research has already resolved them (otherwise the CLI writes explicit TODO placeholders). When upstream sources are known, also pass `--upstream-releases <url>`, `--upstream-compose <url>`, and `--upstream-env <url>` as applicable so `variables.json` starts with the current repository shape. `--upstream-releases` accepts only a supported GitHub releases/tags/tree version source; documentation or changelog pages belong in `upstream.docs` and are rejected for `releases`. The command refuses duplicates and runs the quality gates automatically.
6. Fill `.env`, `docker-compose.yml`, `variables.json`, `README.md`, `CHANGELOG.md`, and `src/` beyond the skeleton. Use `docs/app-package-redesign-spec.md` for the V3 package shape, native-variable bindings and port publishing defaults. Keep upstream listeners and Compose mappings unchanged when changing only consumer policy; do not introduce legacy platform port or URL aliases. In the image environment section, keep only required and user-facing essentials, the single Docs URL, vars actually used by Compose and up to 5 unused vars commented out. Mirror the image section layout from `metadata/templates/new-app/.env.tmpl`. Use braced `${VAR}` references throughout, not bare `$VAR`.
7. When the app needs a custom image, start from `metadata/templates/new-app/Dockerfile.tmpl` and keep the standard OCI labels (`org.opencontainers.image.*`) unless there is a documented exception.
8. Give published ports inline purpose comments. Record source URLs in `upstream`, use fixed Compose image tags and use `edition` with service `image.tagFrom` for selectable versions. Use braced `${VAR}` for native environment references. List every install version in one `edition` entry per complete distribution package. Root `services` describe the root Compose, not the first listed version. If versions share the same non-root Compose and `.env`, declare a `versionDirs` group `{ "directory": "<highest-version>", "versions": ["<other-version>", ...] }` and place assets in `versions/<directory>/`; otherwise give differing versions own `versions/<version>/docker-compose.yml` and `.env`. If a version needs different services or access, declare `versionServices[<version>]` and ship its assets in the resolved version directory. Use separate distribution directories only for actual distributions, with an exact root `edition` index.
9. Register any new translatable env key in `i18n/translation.json`.
10. Healthchecks should default to the main app container only. Add healthchecks to sidecar or dependency containers only when the official upstream compose explicitly defines them or the task explicitly requires them.
11. Document first-start-only behavior in the relevant service, endpoint, or credential note, and explain supported rotation separately. Do not add `env.first_startup_only`.
12. Declare verified credential sources under the corresponding `ports[].endpoints[].credentials[]`. When users create the first account interactively, explain that in the endpoint note without inventing credentials.
13. Keep `apps/<app>/CHANGELOG.md` as the single source of app change history. Use a pure-date heading `## YYYY-MM-DD` as the first-level heading for the initial change batch (the template already injects today's date); list the initial package changes below it. Do not duplicate changelog content into `README.md`.
14. Run `.venv/bin/libs app-gen-readme --app <app> --json` after metadata or README marker content changes so generated sections stay current.
15. For dependency images such as PostgreSQL, MySQL, MariaDB, Redis, or pgvector, prefer `x.x` tags even when upstream examples show `x.x.x`, unless exact patch pinning is demonstrably required. Hard-coded dependency `x.x.x` tags in `docker-compose.yml` are policy drift and should be normalized before handoff.
16. Author `apps/<app>/tests/cases.yml` per `docs/app-tests.md`: keep the built-in adaptive checks and add the minimum app-specific cases the defaults cannot cover, such as `http-basic` for an authenticated console or API, `web-access` for a dedicated health endpoint, or `script` only when built-ins are insufficient. Do not add a case that duplicates a default check.
17. Before validation, run fast preflights: probe registry/docs URLs with a 2s per-attempt budget and at most 2 retries, using the remote host's egress when local access fails; run `.venv/bin/libs app-check --app <app> --gate database` for non-blocking lifecycle information; `libs app-deploy` then auto-selects a free 9000-9999 port if a published port is occupied.
18. Run the `deploy-validation` skill to prove the app deploys.
	If shipping multiple install options, run `libs app-check --batch --app <app> --json` and verify each option in a separate disposable instance, using the [same per-version checks as an update](../app-update/SKILL.md#steps). Treat every option as new, including `latest` if offered; record the resolved version or digest for floating tags. Do not ship options without runtime evidence.
19. Assign a maintenance cadence and update policy: write the app into the matching buckets of `metadata/maintenance.yaml` (apps not listed inherit the monthly/patch-minor defaults), and state the assignment in the report. The owner reviews it at merge.
20. Write the catalog working copy from the upstream research: copy `metadata/templates/catalog.json` to `metadata/.catalog/<app>.json` (run `libs catalog-pull --app <app> --json` instead when the app already has an entry) and fill trademark, summary, overview, description, websiteurl, screenshots, and `catalogBindings`. Choose `catalogBindings` from `metadata/catalog-taxonomy.json` when it exists; parent/child keys must be valid. Keep `summary` to at most 8 words (prefer 5 or fewer) and `overview` to at most 30 words (prefer 20 or fewer); the `catalog-seed` skill is the canonical reference for these limits. `metadata/.catalog/` is a gitignored local working copy and must not be committed. The owner seeds Contentful with `.venv/bin/libs catalog-push --app <app> --apply`; AI never writes Contentful directly. If the task is only catalog authoring for an existing app, use the `catalog-seed` skill instead of `new-app`.
21. After validation passes and the catalog working copy exists, sync the new app and its catalog data to the test server's websoft9 store: `.venv/bin/libs appstore-sync --app <app>`. The catalog source is the local `metadata/.catalog/<app>.json`, so the sync only carries it when this machine has the working copy. Preflight the `websoft9` container with a <= 10s check; when it is absent or unreachable, skip the sync and record it as skipped.
22. Produce a short test report.

## Output

- created files
- upstream references
- automated validation result
- risks
- assigned cadence and update policy
- owner E2E focus

## Rules

- Existence is decided by `.venv/bin/libs list --include-archived`, never by checking `apps/<app>/` alone; an archived or internal app also counts as existing.
- If `<app>` exists, stop at step 1, report its status/scope, and ask the user; never fall through to creation.
- The CLI input contract is `metadata/new-app.schema.json`; the issue itself is prose, AI converts it to flags.
- The CLI scaffold reads `metadata/templates/new-app/`.
- Prefer official images or trusted upstream images.
- Keep the app aligned to repository conventions.
- `variables.json` should declare the `upstream` structure explicitly when sources are known. `upstream.image` is required for version discovery. `upstream.releases` must be a supported GitHub releases/tags/tree version source; put documentation pages in `upstream.docs`. `compose.compose` and `compose.env` should be considered during research and scaffold completion, but all optional sources should be omitted when not applicable or not verified.
- Use `upstream.image` for the registry source and `edition` for supported versions. Never write `version_from`, `fork_url`, or `requirements.url`.
- Do not change unrelated apps.
- Produce the report in the same language the user used unless the user asks otherwise.
