# App Package Migration Acceptance

Track only unresolved issues, pending decisions, and verification still to perform. Remove completed items, and remove an app's row when none remain. An app's absence from the list does not mean it passed acceptance. Database end of support is advisory and does not block migration acceptance; check it with `libs app-check --app <app> --gate database`.

Migration acceptance requires the package gates, successful startup with the default configuration, and a reachable primary entry point. Test additional behavior only where the migration changed it: verify the application's actual database connection for binding changes, recreate the instance with the same volume for storage changes, and exercise the affected initialization or authentication flow. Do not rerun the full functional suite for unchanged behavior. If an image is unavailable or the test environment is unsuitable, record the check as blocked or not verified, not passed.

Run `libs app-acceptance` to generate one row per app, distribution and declared install version. `static` and `case_definitions` contain static check results. `runtime` uses only evidence matching that selection and its `package_revision`. Older records with a missing or mismatched fingerprint remain historical; see `evidence_match` for the reason. The top-level `ok` covers static gates only. Missing runtime evidence remains `not-verified`.

Maintain sanitized results in [app-runtime-evidence.json](../metadata/app-runtime-evidence.json), without raw logs or instance configuration. Use the package fingerprint from the isolated verification report. Do not backfill historical results with a fingerprint from a current static check. A fingerprint identifies a source package snapshot, not an image digest, and does not cover non-default configurations or checks that were not run.

Preview an isolated smoke report with `libs app-evidence-record --app <app> --report <path>`; add `--dist <distribution>` to select a result when the report covers multiple distributions, then add `--apply` to record it. Import only the startup, entry probes, and cleanup that actually ran. Authentication, database, core functionality, and persistence still need separate evidence. Superseded package revisions stay in that selection's `history`.

The current list has no pending items. This does not mean runtime acceptance is complete for the entire library.

## Historical Notes

- **2026-12-08 follow-up:** The 22 apps on the previous list passed the V3 batch static package gates. The remote acceptance environment was restored (Docker 29.1.3, Compose 2.40.3).
- **Evidence backfill:** The original acceptance record is available via `git show f8c9cb8b:docs/app-package-migration-acceptance.md`. The ledger includes historical checks that could be matched to the current default package. Reuse historical evidence only when the version, configuration, and result can all be confirmed. Older or non-default configurations and untested behavior do not count as a pass for the current package.