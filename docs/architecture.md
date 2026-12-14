# Architecture

This repository is a library of independent app packages, not one runtime service.

For task-specific instructions, start at the [maintainer entry points](../README.md#maintainer-entry-points). This page maps repository responsibilities; it does not define command behavior or release policy.

## Repository Responsibilities

| Area | Owns |
| --- | --- |
| [`apps/`](../apps/) | Active, independently runnable Compose packages and app-local tests. The selected upstream Compose is the preferred runtime baseline when available. |
| [`archive/apps/`](../archive/apps/) | Archived packages outside active maintenance. Restore previews are non-destructive; moving a package into `apps/` requires it to pass V3 gates. |
| [`metadata/`](../metadata/) | Schemas, shared dictionaries, maintenance and archive data, and scaffold templates. These define shared inputs, not execution workflows. |
| [`cli/`](../cli/) | The `libs` interface and reusable operations for packages, validation, deployment, testing and maintenance. |
| [`ci/scripts/`](../ci/scripts/) and [workflows](../.github/workflows/) | Automation helpers and GitHub triggers, job orchestration, and artifact publishing. Reuse CLI operations where they already implement the package behavior. |
| [`skills/`](../skills/) and [Issue routing](../.github/skills/libs/SKILL.md) | Canonical procedures, judgment and handoff rules. Chat adapters are generated from the [command manifest](../skills/commands.manifest.json); they do not own the underlying procedure. |
| [`cli/tests/`](../cli/tests/) and [`tests/`](../tests/) | Repository-level CLI, build and Skill regression tests; separate from app-local use cases. |
| [`docs/`](.) | Product direction, canonical contracts and maintenance procedures. Historical documents are references, not active package rules. |

## Package And Delivery

`docker-compose.yml` is the runnable deployment definition. `.env` supplies native application configuration, and `src/` contains package assets such as files mounted by Compose. `variables.json` supplies metadata for tooling and Appstore delivery. The [V3 package contract](app-package-redesign-spec.md) is authoritative for service, port, database and credential declarations. Repository-wide data stays outside individual packages.

A package can run directly with Compose. The same package is the source for the [Appstore delivery pipeline](appstore-release-spec.md). Skills guide maintenance decisions, the CLI executes repeatable operations, and CI orders checks and publication. Static validation does not replace runtime evidence or owner E2E acceptance.

Shared invariants:
- follow the network requirements of the package and its deployment mode
- prefer official images or trusted upstream images
- env naming follows repository conventions
- every referenced `src/` file must exist
- changes to runnable behavior should be verified by deployment
- machine-readable metadata stays language-neutral; user-facing text belongs in docs, app READMEs, templates, or Contentful

Maintenance architecture:
- cadence decides when an app is checked
- update policy decides what kind of version change is allowed
- machine-readable maintenance metadata lives in `metadata/maintenance.yaml`
- machine-readable archive metadata lives in `metadata/archive.yaml`
- issue is the work unit
- AI report is the handoff to owner E2E

Authority:
- product direction: `docs/vision.md`
- app development rules: `docs/code_owner.md`
- AI delivery process: `docs/ai-sdlc/README.md`
- upstream discovery rules: `docs/upstream-spec.md`
- AI execution hints: `AGENTS.md` and `.github/copilot-instructions.md`

## Legacy Boundaries

Use current contracts for active packages. Legacy readers may remain for archives or compatibility; an old module, command, workflow or document is not a removal candidate until its callers and replacement are known. Check CLI entry points, CI jobs, generated adapters, documentation and regression tests before removing or moving it.
