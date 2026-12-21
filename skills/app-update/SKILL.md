---
name: app-update
description: Use when the user wants to implement an approved app update after assessment, update one app to a target version, adjust app files, run validation, and produce a short test report. Trigger phrases: update app, implement update, 升级应用, 更新应用, update <app> to <version>.
---

# App Update

Implement one approved app update with minimal app-local changes.

When neither the caller nor an approved assessment selects a target, discover a stable candidate and gather upstream references. Continue implementation automatically when the candidate is clear and fits the maintenance policy. A major version jump by itself does not require owner confirmation in this workflow, because the task is to update repository packaging rather than migrate a user's live instance. Stop and obtain owner confirmation when the candidate is ambiguous, risky for the package itself, `review-first`, or multiple reasonable targets exist.

This skill follows `docs/ai-sdlc/03-update-pipeline.md`, `docs/ai-sdlc/05-quality-gates.md`, and `docs/ai-sdlc/06-test-report-format.md`.

Supporting files in this skill:

- `checklist.md`
- `prompt-fragments.md`
- `report-template.md`

## Inputs

Access declarations are required. Missing access blocks checks and publishing; repair incomplete metadata from verified current-default service/protocol/path facts. Never remove a declaration or use an empty array merely to make a gate pass.

When access metadata or its target listener changes, follow the V3 access section of `docs/app-package-redesign-spec.md` and `metadata/access-types.json`. Verify `services.<service>.ports[]` from upstream and Compose facts. Keep the service, container port and transport stable unless an intentional runtime change requires otherwise, use native-variable `bindings`, and run `libs app-check --app <app> --gate access`. Optional internal service ports use `public: false` without domain/HTTPS and do not require Compose `ports`/`expose` changes; do not declare workers, init/migration components, databases or gateway-only backends. Include `access_metadata` warnings. Metadata-only edits do not prove reachability; deploy-test changed runtime inputs. Never reintroduce legacy port or URL aliases or add downstream proxy behaviour.

Re-check every group's `public` against the V3 access defaults whenever ports are added or touched. Keep upstream Compose mappings unchanged when only the consumer's publishing policy changes.

For new services or ports, or when their responsibility or usage changes, follow the [service and port naming rules](../new-app/SKILL.md#service-and-port-naming). Keep existing identifiers when their meaning has not changed; a new version alone is not a reason to rename them.

For database metadata, declare verified V3 service-level providers and native bindings using `metadata/database-types.json`; run `libs app-check --app <app> --gate database-metadata`. Do not change runtime inputs merely to populate metadata or claim live connectivity from a static check.
For pre-startup secrets, use `services.<service>.secrets[]` with explicit `name` and `generator` from `metadata/secret-rules.json`. Verify required formats upstream, run `libs app-check --app <app> --gate secrets`, and preserve existing instance values.

For upstream metadata, keep `upstream.image` as the version source and only use supported GitHub releases/tags/tree URLs for `upstream.releases`; move documentation pages to `upstream.docs`. Run `libs app-check --app <app> --gate upstream` after changing these fields.

When upstream authentication needs initial credentials or a token, use the official Compose/setup instructions as the baseline and preseed per-instance values through V3 service secrets. Declare the matching endpoint `credentials`; for file-based token inputs, materialize the generated secret with an app-local `src/` startup script and document first-start-only behavior and existing-volume impact.

- app name (required)
- version action for multi-version changes: update an existing line, add an install option, retire an option, or switch the install default. Record the current and target options as applicable. Off-list targets use a manual update issue and the same actions and validation as the [maintenance scan](../../docs/upstream-spec.md#scan-outputs). Adding an option never implicitly changes the default. Do not retire the default without a replacement or treat any of these actions as an installed-data migration.
- When versions share one non-root Compose and `.env` layout, declare a `versionDirs` group `{ "directory": "<version>", "versions": ["<version>", ...] }`: `directory` is the declared highest numeric version in the group and implicitly uses `versions/<directory>/`; listed versions share it. Otherwise use own `versions/<version>/` for differing Compose or env inputs that still fit the shared service declarations. Resolution order is `versionDirs`, own `versions/<version>/`, then root Compose and `.env`. When a version needs different services or access, declare its complete map in `versionServices[<version>]` and ship `docker-compose.yml` and `.env` (plus `src/` when used) in the resolved version directory. Root `services` describe the root Compose. `requirements` is shared by every version in the distribution. Apply an approval only to the named distribution, and keep the outer `edition` index synchronized with its manifest.
- target version for add, update or default switch (optional at entry; required before editing, and may be auto-detected when the choice is clear). For retirement, identify the exact option to remove instead.
- upstream references (required before editing files)

## Steps

1. Read repository facts with `.venv/bin/libs app-info --app <app> --json` first; it returns version, DB lifecycle, ports, images, credentials, tests, and maintenance metadata in one call. Open `apps/<app>/` or notes only for details it does not cover.
2. Read the approved assessment before searching for candidates. Reuse its selected version, upstream references, risks, and required validation. If it conflicts with the requested version, or its findings no longer apply to the current package or the selected image is unavailable, stop for clarification or reassessment rather than silently selecting another tag. Treat a recommendation as distinct from approval; do not bypass `review-first`, `defer`, or `skip` because a version is listed. If neither the caller nor an applicable approved assessment selects a version, assess candidates under the maintenance and image-tag policies.
3. Read `docs/app-package-redesign-spec.md` before touching `.env` or `docker-compose.yml`. Use native variables and mirror `metadata/templates/new-app/.env.tmpl` for layout.
4. Record the selected target version and its source before editing. Do not replace an explicitly selected tag just to apply a general tag preference.
5. Use applicable upstream release notes, upgrade notes, image tags, and requirements from the assessment; research missing or stale facts only.
    When upstream provides Compose for the target version, use it as the baseline for runtime changes. Preserve its service topology, native variables, and initialization unless a concrete compatibility issue or V3 requirement needs a change. Explain each material deviation; do not replace known-good local configuration wholesale or invent an upstream Compose when none exists.
    For a release of a coordinated stack without an edition binding (e.g. Supabase), pin the upstream release and matching Compose and env sources. Compare the service list, image references, native inputs and initialization assets against that exact release; document intentional differences. Keep only the new stack release in `edition`; older releases remain in history or prior artifacts, not as fresh-install choices. This does not migrate existing instances.
6. Update only the files required for the target version and any app-local files that must change to satisfy current repository quality gates or generation rules, typically `.env`, `docker-compose.yml`, `variables.json`, `README.md`, `CHANGELOG.md`, and `src/`.
7. Keep changes app-local unless the task explicitly requires cross-repo updates.
8. Apply the version tag policy from `docs/devops-spec.md`: prefer `x.x`, use `x.x.x` only when exact patch pinning is required.
9. If new translatable env keys are introduced, register them in `i18n/translation.json`.
10. When `.env` is touched, keep the "image environment variables" section intact and mirror the template layout in `metadata/templates/new-app/.env.tmpl`: keep the section banner, the Docs URL, the "Used by docker-compose.yml" group, and the commented "Not used by default" group. Refresh the single Docs URL if the upstream changed, keep only the variables required by the current package shape plus any user-facing essentials, keep the used vars aligned with `docker-compose.yml`, and keep commented unused vars at no more than 5. Use upstream native variables with V3 port-level `bindings` instead of platform URL or port aliases. Whenever `.env` is touched at all, convert every environment-variable reference in the whole file to the braced form `${VAR}`; do not leave bare `$VAR` in the file even on lines that were already present.
11. When `docker-compose.yml` is touched, ensure every published port line carries an inline `# purpose` comment and that no `# image:` / `# docs:` source comments remain — image and documentation sources live only in `variables.json` `upstream`. Convert every environment-variable reference in the whole file to the braced form `${VAR}` (for example `${W9_REPO}`), not just the lines being changed.
12. Record first-start-only behavior in the relevant service, endpoint, or credential note. Document supported rotation in the README or Notes; do not add a first-startup list or rotate initialized credentials on rebuild.
13. Declare verified credential sources on `ports[].endpoints[].credentials[]`. If the first account is created interactively, explain that in the endpoint note without inventing credentials.
14. Healthchecks should default to the main app container only. Add healthchecks to sidecar or dependency containers only when the official upstream compose explicitly defines them or the task explicitly requires them.
15. If the target app has app-local drift against the current repository rules (for example template, metadata, env policy, or generated README expectations), fix the minimum blocking or directly relevant items as part of the same update.
16. Keep `apps/<app>/CHANGELOG.md` as the single source of app change history. Use a pure-date heading `## YYYY-MM-DD` as the first-level heading for each change batch; list all changes for that date below it. Do not duplicate changelog content into `README.md`.
17. Run `.venv/bin/libs app-gen-readme --app <app> --json` after metadata or README marker content changes so generated sections stay current.
18. For dependency images such as PostgreSQL, MySQL, MariaDB, Redis, or pgvector, prefer `x.x` tags even when upstream examples show `x.x.x`, unless exact patch pinning is demonstrably required. Hard-coded dependency `x.x.x` tags in `docker-compose.yml` are policy drift and should be normalized before handoff.
19. Verify braced references: scan the touched `.env` and `docker-compose.yml` for any remaining bare `$VAR` reference (for example `grep -nE '\$W9_[A-Z_]+'`); fix every hit to `${VAR}` before handoff. A file that was touched must contain no bare `$VAR` anywhere.
20. Ensure `apps/<app>/tests/cases.yml` exists and reflects the app's real functional path. Follow `docs/app-tests.md`: keep the built-in adaptive checks and add the minimum app-specific cases the defaults cannot cover, such as `http-basic` for an authenticated console or API, `web-access` for a dedicated health endpoint, or `script` only when built-ins are insufficient. Do not add a case that duplicates a default check.
21. Before validation, run fast preflights and act on the result instead of retrying long timeouts:
    - registry/docs reachability: probe each target URL with a 2s per-attempt budget and at most 2 retries; if local egress fails, use the remote host's egress for version and documentation lookups;
    - database lifecycle: run `.venv/bin/libs app-check --app <app> --gate database`. Report EOL as a non-blocking advisory; do not change the upstream default database solely because of EOL;
    - target port availability: `libs app-deploy` checks published ports and auto-selects a free 9000-9999 port. Use the returned `port_overrides` and `base_url` for follow-up tests.
22. Reconcile the assessment handoff with the implemented package before deployment. Resolve unknowns needed for the required checks, and update the handoff with the reason if the configuration, expected images, or validation scope changed; material deviations from approval require reassessment. Pass the selected version, intended configuration, expected service images, and required checks with their pass conditions to `deploy-validation`. Use the `base_url` from the same deployment for `app-tests`. Verify actual image evidence against the selected target before crediting runtime results; a different or unconfirmed image is not a pass for this candidate.
    For a multi-version package, list the new and retained `edition` choices affected by the change and why. Include the new default when the default changes and every option that uses changed shared runtime inputs; note why any retained option is unaffected. Compare each affected option with its official Compose or documented requirements. Share the root Compose where requirements agree; when multiple versions share the same non-root Compose and `.env`, use one `versionDirs` group (highest version as `directory`) instead of duplicate version directories; use own `versions/<version>/` for differing Compose or env inputs that still fit the shared service declarations. If those declarations cannot describe both versions, use `versionServices` only with complete per-version declarations, or do not advertise both.

    Run `libs app-check --batch --app <app> --json` to validate all declared options statically. For each new or affected retained option, use `libs app-deploy --app <app> --instance-id <unique-id> --version <version> --target local|remote` (choose the configured test target); include `--dist <distribution>` when working from a distribution index. Run `libs app-tests --app <app> --instance-id <unique-id>` against the same target and deployment root, then clean up only that disposable instance. Confirm effective images or framework version, startup, the main entry and affected behaviors such as initialization or database connectivity. Record the app, distribution, version and package revision with the test results. For floating tags, record the resolved version or digest. Unaffected retained options do not need a rerun.
23. Direct `appstore-sync` is only for a flat package whose root Compose and revision match what was validated. Follow the repository's preflight rule when that sync is in scope. For a distribution index, validate the filtered Appstore artifact instead. Do not select the first listed version or use a version override to substitute for evidence. Consumer installation is a separate acceptance responsibility.
24. Produce a short [test report](../../docs/ai-sdlc/06-test-report-format.md) with separate static and runtime results for each new or affected retained option. If required evidence fails or is missing, do not mark the package `ready-for-e2e` or claim that option is supported by the update.

## Output

- files changed
- target version
- automated validation result
- risks
- owner E2E focus

## Rules

- Do not start implementation for a `review-first` candidate unless the owner has approved continuation.
- When only an app name is provided, the workflow should normally detect the best stable target version and continue automatically. Ask the owner before editing only when the detected target is ambiguous, risky for the package itself, `review-first`, or otherwise needs judgment beyond the documented maintenance policy.
- A major version jump such as `3.x -> 4.x` is not by itself a reason to pause for owner confirmation. This workflow updates repository packaging and validation artifacts, not a live-instance migration.
- Keep the smallest correct change.
- The update is not a blind version bump. The changed app must still pass the current quality gates after the work is complete.
- Do not perform broad cosmetic template re-alignment. Fix only the app-local conformance items that are blocking, directly relevant to the update, or required by current gates and generators.
- Use `upstream.image` for the registry source and `edition` for supported versions. Never write `version_from`, `fork_url`, or `requirements.url`.
- Do not hand off an app whose only functional coverage is the default adaptive checks when its core path needs an app-specific check; author or refresh `apps/<app>/tests/cases.yml`.
- Prefer official or trusted upstream images.
- Produce the report in the same language the user used unless the user asks otherwise.
- Use `report-template.md` when the user asks for a formal implementation report.
