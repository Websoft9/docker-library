# Prompt Fragments

## Candidate Classification

Classify the candidate as `patch`, `minor`, `major`, or `security` using the upstream version and release notes. If the upstream page is a prerelease, beta, or rc, default to `skip` unless the user explicitly asks for prerelease testing.

## Risk Review

Assess whether the update may affect:

- container image tag behavior
- docker compose compatibility
- env keys or defaults
- mounted config files under `src/`
- initialization or login flow
- database or storage compatibility

## Decision Rule

Choose one result only:

- `auto-update`: safe to start implementation now
- `review-first`: owner should review before implementation
- `defer`: track and revisit in the next cadence
- `skip`: no update work should start for this candidate

A major version jump alone is not enough to choose `review-first`. For this repository, prefer `auto-update` when the package-side changes are clear. Reserve `review-first` for `manual-major` policy, ambiguous upstream packaging facts, or materially risky package changes.

## Validation Handoff

For `auto-update` and `review-first`, identify the intended configuration and expected image by service for the exact candidate. Cite sources, mark unresolved expectations, and give each required check a mode, observable pass condition, and evidence to capture. Plans are not runtime evidence or owner approval. For `defer` and `skip`, state why validation is not scheduled.

## DB Decision Rule

Candidates = alive tracks from `metadata/db-lifecycle.json` with version >= the vendor-tested minimum from official release notes or docs. LTS/stable tracks outrank innovation/short-term tracks. A DB major above the vendor-tested upper bound is not eligible.

Read the effective bundled Compose image, lifecycle facts from `metadata/db-lifecycle.json`, vendor bounds from official docs, and availability from live registry tags. Service `providers` and `bindings` describe connections, not version compatibility.

An EOL bundled DB track is a P1 finding: report the best LTS candidate with a reason, but do not block the main version decision on it.
