# Prompt Fragments

## Access Rule

Missing access blocks restore before movement; populate verified entries or confirm no network entry before retrying.

Follow the V3 access section of `docs/app-package-redesign-spec.md`. Check the restore preview for invalid or unknown legacy access. If migrating, add V3 service port groups from verified facts, not automatic key translation. Check `access_metadata` and run `libs app-check --app <app> --gate access` after restore.

## Restore Rule

Restore only moves an archived app back to active maintenance; it does not release a new version. A stale version must go through the app-update skill first.

Inspect `database_metadata`, `restore_ready`, `blocking_gates`, and `todo`. Follow `docs/app-database-connection-spec.md` and verified Compose/native sources to migrate the selected archive to V3 before actual restore. Repeat the preview until `restore_ready` is true. Never infer new declarations from legacy names alone or mass-rewrite archives.

## Routing Rule

If the app is active or missing instead of archived, do not restore. Route to `app-update` (active) or `new-app` (missing).

## Batch Rule

Batch restore is only valid when all apps share the same cadence and update policy.
