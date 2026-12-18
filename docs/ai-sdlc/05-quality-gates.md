# Quality Gates

Gate 0: Structure
- required files exist
- `src/` files match volume mounts
- declared `upstream.image` and `upstream.releases` pass `app-check --gate upstream`; `upstream.releases` must map to a supported GitHub release/tag/tree source, while documentation pages belong in `upstream.docs`

Gate 1: Policy
- env keys follow project rules
- URL and login variables are used correctly
- use native environment keys and service-scoped V3 descriptors; do not add legacy platform aliases
- yaml and json are valid
- access declarations pass `app-check --gate access`; unknown or unverified facts remain explicitly reported rather than inferred; internal-scope ports use `public: false`, have no domain/HTTPS requirement, and need no Compose `ports`/`expose` change while public ports still require Compose listener evidence
- `versionDirs` shared-layout declarations pass `app-check`: directory and grouped versions are declared in `edition`, the directory is the group's highest numeric version, no version is duplicated/self-listed/chained, and mapped `docker-compose.yml` plus required `.env` assets exist; consumers resolve `versionDirs`, own `versions/<version>/`, then root Compose and `.env`
- missing access fails the declaration gate and publishing; every active app provides verified entries or an explicitly justified empty array
- access dictionary changes pass Schema, role/protocol reference, semantic, safety, template, full/incremental publishing and appstore-sync tests; see the V3 access section of `docs/app-package-redesign-spec.md`
- new or changed secret declarations/inputs pass `app-check --gate secrets`
- secret generation profile changes pass dictionary Schema, documented-example consistency, parameter-validation, and shared-metadata delivery tests; application-specific lengths/formats require upstream evidence, not inference from examples alone
- PRs that only change existing application directories validate the affected packages and their test definitions. Shared changes and application directory removals run the full package gates. Neither check proves that a package ran.
- library publishing verifies artifact SHA-256 checksums and requires rebuilt per-app archives to match their content in the full archive. Do not publish saved instances or their credentials.
- PR checks exercise the producer's full dev artifact build with fixture catalog inputs and no upload. Distribution indexes are verified through that artifact path, not through the direct single-package Appstore sync.
- before syncing a PR image candidate, verify that its application, staged Compose image, and registry digest match the build record. Candidate sync prepares the owner environment; it does not verify installation or core functionality.

Gate 2: Deploy
- `docker compose config` passes
- `docker compose up -d` succeeds
- required containers reach running or healthy state
- for a multi-version update, validate all declared editions statically and verify startup in a separate rendered instance for each new or affected retained version; a default-only smoke test does not cover alternate versions

Gate 3: AI Verification
- homepage or main port is reachable
- initialization path is checked when possible
- changed runnable access behavior verifies the actual service listener, protocol and path; declaration-only edits require static access evidence, not a fabricated deployment result
- logs show no blocking error
- AI writes a report with evidence and risk
- for each new or affected retained version, record the effective image or runtime version, main entry and affected functionality in the [test report](06-test-report-format.md). Do not mark the package `ready-for-e2e` if any required version check failed or lacks evidence. Unaffected retained versions do not require a rerun for this update.
- secret runtime changes verify generated values against an authenticated app path and retain matching keys/data on recreation; template-only validation is not authentication or rotation proof
- verify the Websoft9 consumer supports object declarations and selected generators before delivery; syncing a dictionary does not install algorithm implementations

Gate 4: Owner E2E
- owner checks install result
- owner checks access result
- owner checks one core user path
- owner decides ship or reject

Ownership:
- Gates 0-3: AI and CI
- Gate 4: Owner only
