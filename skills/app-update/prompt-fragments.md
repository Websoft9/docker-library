# Prompt Fragments

## Access Rule

Missing access blocks validation and publishing. Preserve declaration completeness and review entries against the current default version/configuration.

Follow the V3 access section of `docs/app-package-redesign-spec.md` and run `libs app-check --app <app> --gate access`. Preserve service/port/transport identity unless the runtime target must change, verify listeners, and report unverified facts. Internal service ports use `public: false` without domain/HTTPS and need no Compose `ports`/`expose` change. Use service-level port groups and port-level bindings, not legacy access or environment aliases. Metadata validity does not prove reachability or domain binding.

## Braced Reference Rule

Whenever `.env` or `docker-compose.yml` is touched, convert **every** environment-variable reference in the whole file to the braced form `${VAR}`. Do not leave bare `$VAR` on old untouched lines of an edited file. Verify with a scan before handoff (for example `grep -nE '\$W9_[A-Z_]+'`). This overrides the urge to keep old lines as-is for cosmetic reasons; the braced conversion is part of a file-level edit, not unrelated churn.

## Minimal Change Rule

Read any approved assessment before searching for candidates. Reuse its selected version and relevant evidence; do not silently replace the tag or treat a recommendation as approval. Update only what is required for the selected target version. Avoid unrelated cleanup, refactors, or speculative improvements.

## Validation Rule

Run the relevant quality gates for the changed app. Pass the selected version, expected service images, and required checks to `deploy-validation`. An unconfirmed or different running image does not count as a runtime pass for that candidate.

When database declarations are touched, verify V3 service-level providers and native bindings per `docs/app-package-redesign-spec.md` and run `libs app-check --app <app> --gate database-metadata`. Keep lifecycle checks separate. For declaration-only changes, report metadata evidence and do not claim a runtime deployment.

## Report Rule

Summarize:

- target version
- changed files
- automated checks
- risks
- owner E2E focus
