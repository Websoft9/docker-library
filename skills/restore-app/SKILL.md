---
name: restore-app
description: Use when the user wants to bring one archived app back to active maintenance, re-enable an archived app, or asks for a restore workflow. Trigger phrases: restore app, unarchive app, bring back app, 恢复应用, 重新上架.
---

# Restore App

Restore one archived app back to active maintenance. This is the inverse of the `archive-app` skill.

This skill follows `docs/ai-sdlc/03-update-pipeline.md`, `docs/ai-sdlc/05-quality-gates.md`, and `docs/ai-sdlc/06-test-report-format.md`.

Supporting files in this skill:

- `checklist.md`
- `prompt-fragments.md`
- `report-template.md`

## Inputs

Access declarations are required. Missing access blocks restore before movement as well as checks and publishing. Repair the archived metadata from verified facts first; an empty array is not an unknown-state fallback.

For V3 access, follow `docs/app-package-redesign-spec.md`. Review the restore preview's `access_metadata`; for a legacy package, do not treat missing or invalid declarations as confirmed no-entry. Verify upstream and Compose facts before migrating to `services.<service>.ports[]` and native `bindings`; do not translate old keys mechanically. Run `libs app-check --app <app> --gate access` after restore; the command does not implement instance opening or domain binding.

Inspect the restore preview's `database_metadata`, `restore_ready`, `blocking_gates`, and `todo`. Migrate the selected archive to V3 before movement. Use verified Compose and native settings for service-scoped `providers` and `bindings`; see `docs/app-database-connection-spec.md`. Do not automatically translate legacy fields or mass-rewrite archives.

- app name (required)
- cadence (optional, default monthly)
- update policy (optional, default patch-minor)

## Steps

1. Confirm the app is archived: run `make install` if `.venv/` does not exist, then `.venv/bin/libs list --include-archived --json`. The app must appear with `status: archived`. If it is active or missing, stop and route: active → `app-update` skill; missing → `new-app` skill.
2. Confirm cadence and update policy with the user (defaults: monthly / patch-minor).
3. Preview with `.venv/bin/libs app-restore --app <app> --cadence <c> --update-policy <p> --dry-run --json`. If `restore_ready` is false, resolve the listed gates in the archived copy and preview again.
4. Run the real restore without `--dry-run` only when `restore_ready` is true. The command checks the package again before moving files.
5. Restore Contentful listing flags: for the restored app, preview `.venv/bin/libs catalog-update --app <app> --fields '{"app_store": true, "production": true}'` and hand the `--apply` run to the owner.
6. Run `libs app-info --app <app> --json`. Compare the first declared edition version and the effective Compose image against upstream; if outdated, hand over to `app-update`.
7. Run the `deploy-validation` skill and produce a short test report.
8. Recommend running `release-readiness-check` before publishing; owner E2E decides.

## Output

- restored app
- cadence and update policy assigned
- metadata changes
- Contentful handoff status
- stale-version assessment result
- owner E2E focus

## Rules

- Restore only apps that exist in `archive/apps/`; never overwrite an existing active app.
- Restore is not release: a stale version must go through `app-update` before publish.
- One app per issue unless the batch shares the same cadence and policy.
- Do not delete app history.
- Contentful updates use the `contentful_management` Python SDK (installed by `make install`). AI previews `catalog-update`; only the owner runs it with `--apply`.
- Contentful listing flags for restore are `app_store` and `production`, both set to `true`. Use the Contentful field ID `app_store`; GraphQL exposes it as `appStore`.
