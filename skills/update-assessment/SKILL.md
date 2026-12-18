---
name: update-assessment
description: Use when the user wants to assess whether an app is worth updating, check for a newer upstream version, or asks for an update decision before implementation. Trigger phrases: update assessment, assess update, 更新评估, 是否值得更新, check if <app> is worth updating.
---

# Update Assessment

Assess whether one repository app is worth updating, before any code change.

This skill implements `docs/ai-sdlc/10-update-assessment-workflow.md`.

Supporting files in this skill:

- `checklist.md`
- `facts-to-collect.md`
- `prompt-fragments.md`
- `report-template.md`

## Inputs

- app name (required)
- candidate version (optional, detected when missing)
- approved version actions and resulting install options, when provided in a scan child issue. Treat the selected actions as one change, confirm the baseline, and assess each action without substituting a target. Parent scan candidates and unselected actions are not approved. A retirement does not have a target release; evaluate the remaining install choices and report any blocker for the approved plan.
- a scan review assessment child with candidate review actions: assessment only. Review the listed candidates and report findings; do not modify package files or treat the candidate as an approved version change.

## Steps

1. Run `.venv/bin/libs app-info --app <app> --json`; it returns version, DB lifecycle, ports, images, credentials, and tests in one call.
2. Run `.venv/bin/libs scan --app <app> --json` and use its output as the primary version fact source. Also run `.venv/bin/libs app-check --app <app> --gate upstream --json`; if it fails, fix `upstream.image`/`upstream.releases` before trusting the scan (documentation pages belong in `upstream.docs`).
3. Run `.venv/bin/libs app-drift --app <app> --json` and use its output as the primary dependency and drift fact source.
4. Read repository files only when the command outputs above are missing required facts.
5. Classify the candidate as `patch`, `minor`, `major`, or `security`.
6. Read upstream release notes, changelog, or upgrade guide.
7. Check whether the candidate fits the app's update policy and cadence.
8. Assess breaking risk for compose, env keys, volumes, init flow, login flow, and data path.
9. Perform a read-only repository conformance screening for the current app package against current quality gates and generation rules. Record only issues that materially affect update cost, safety, or readiness; do not expand into a full implementation review.
10. Assess the database dependency when `.venv/bin/libs app-drift` lists a DB engine image:
   - Read `package_images` from the existing `app-drift` or `app-info` JSON output for the bundled image's package default. Use `resolved_image` when present; a `null` value is unresolved, not a version. This is not the image of a deployed instance or a selected edition.
   - Read `metadata/db-lifecycle.json`; if the engine is missing or the snapshot is stale (older than 45 days), run `.venv/bin/libs db-refresh` first.
   - Read the vendor-tested minimum from official release notes or docs, not connection declarations.
   - Compute candidates: alive tracks with version >= vendor minimum; LTS/stable preferred over innovation/short-term.
   - Judge the vendor-tested upper bound from release notes or docs; untested majors are not eligible.
   - If the bundled DB track is EOL or a better LTS candidate exists, report a DB finding with recommendation and reason. It does not block the main version decision.
11. Decide one result: `auto-update`, `review-first`, `defer`, or `skip`.
12. For `auto-update` and `review-first`, prepare the validation handoff for the exact candidate. Use the target-version upstream Compose when available and the current package defaults as baseline facts, not as proof of candidate behavior. Record expected images by service for the intended configuration, including dependencies needed for the checks. Cite the source for each expectation; mark unknown values `unresolved` and say what must be confirmed before validation. List only checks required by the proposed changes and risks, with a validation mode, observable pass condition, and evidence to capture. If the scope is declaration-only, list the required static checks and why runtime is not required. For `defer` or `skip`, state that no validation is scheduled and why.

## Output

A short assessment report:

- candidate version
- candidate class
- decision
- short rationale
- repository conformance finding (`ok`, `minor-fixes`, or `blocking-fixes`) with short scope note
- database finding (current, min, recommendation + reason, or `no change`)
- upstream references
- validation handoff: intended configuration, expected service images with sources, required checks and pass conditions, and unresolved prerequisites
- owner attention points

## Rules

- Assessment only. Do not edit any files. Exception: `.venv/bin/libs db-refresh` may run to refresh the shared `metadata/db-lifecycle.json` fact snapshot.
- The conformance screening is read-only and scoped. Check for structural, policy, metadata, or generated-doc drift only when it could change the update decision, increase implementation scope, or block validation.
- Typical screening targets include required files, `src/` mount alignment, JSON/YAML validity, env key policy, `variables.json` required fields, and README generation compatibility.
- DB findings use the effective bundled Compose image and `metadata/db-lifecycle.json`. Vendor compatibility bounds come from official docs; service `providers` and `bindings` describe connections, not version bounds.
- Never pick a DB major above the vendor-tested upper bound; prefer LTS over innovation.
- An EOL'd current DB version is a P1 finding; report it even when the app itself needs no update.
- `auto-update` means an implementation issue may start now.
- `review-first` means stop after assessment and wait for owner approval.
- `defer` means record the candidate and check again in the next cadence.
- `skip` means no update work should start for this candidate.
- A major version jump by itself is not a reason to choose `review-first`. This repository updates packaging and validation artifacts, not a user's live-instance migration.
- Use `review-first` for major updates only when the app's maintenance policy is `manual-major`, or when the package-side facts are ambiguous or materially risky.
- Prefer `x.x` image tags. Use `x.x.x` only when upstream has no usable `x.x` tag or exact patch pinning is required (see `docs/devops-spec.md`).
- Report in the same language the user used.
- Use `report-template.md` when the user asks for a formal assessment report, or when the adapter layer explicitly requests formal output.
- If `.venv/bin/libs app-drift` returns `not-declared` or `source-error`, AI may research missing upstream sources, but should not redo local dependency inventory already produced by CLI.
