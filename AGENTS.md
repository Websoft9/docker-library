# AGENTS

Use this file as the fast entry point for AI agents working in this repository.

## Repo Summary

`docker-library` is a library of 100+ Docker Compose application packages under `apps/`.
Each app is independent and should be runnable with `docker compose up`.

## Start Here

Read in this order:
1. `docs/vision.md`
2. `docs/architecture.md`
3. `docs/code_owner.md`
4. `docs/app-package-redesign-spec.md`
5. `docs/runtime-app-spec.md`
6. `docs/ai-sdlc/README.md`
7. `docs/upstream-spec.md`
8. `.github/copilot-instructions.md`

## Core Rules

- Treat each `apps/<app>` directory as one deployable unit.
- Start app work with `libs app-info --app <app> --json`. It returns version, database lifecycle, ports, images, credentials, and tests in one call; open app files only for details it does not cover.
- Keep changes minimal and app-local unless the task is explicitly cross-cutting.
- When creating, updating, or migrating an app, review its top-level `README.md`, `CHANGELOG.md`, and `Notes.md` (if present). Keep their prose in English and follow [App Documentation](docs/code_owner.md#app-documentation).
- V3 access declarations live in `services.<service>.ports[]` and follow the V3 access section of `docs/app-package-redesign-spec.md` and `metadata/access-types.json`; run `libs app-check --app <app> --gate access`. Confirm that an app has no network entry before omitting its port declarations; do not add a top-level `access` field. Use verified current-default facts, not old surface keys or URL-helper inference. Static port evidence is not runtime reachability or proxy support. Internal-scope services may declare optional ports with `public: false` and no domain or HTTPS requirement without changing upstream Compose; do not expose workers, init/migration components or gateway-only backends.
- `upstream.image` is required for version discovery; `upstream.releases` must map to a supported GitHub releases/tags/tree version source, and documentation pages belong in `upstream.docs`. Run `libs app-check --app <app> --gate upstream` or `libs upstream-check --app <app> --json`. When upstream needs initial credentials or tokens, preseed per-instance values with V3 service secrets and declare matching endpoint credentials; document official Compose deviations and first-start-only limits.
- Prefer official images or trusted upstream images.
- If `docker-compose.yml` references `./src/...`, the file must exist.
- Use native application variables and the V3 package contract in `docs/app-package-redesign-spec.md`. Read it and `metadata/templates/new-app/.env.tmpl` before editing `.env` or `docker-compose.yml`. Do not add legacy `W9_*` variables to V3 packages.
- Runtime/scaffold apps follow `docs/runtime-app-spec.md` (entrypoint hooks + optional `DATABASE_URL`).
- Validate by deployment when the task changes runnable behavior. `libs app-deploy` auto-selects a free 9000-9999 host port on conflict and returns `base_url`; pass that URL to `libs app-tests --base-url`.
- Quick network checks use a 2s per-attempt budget with at most 2 retries. If a target URL is unreachable locally, switch to the remote host's egress instead of extending local timeouts.
- After a successful app update or new app with substantive changes, run `libs appstore-sync --app <app>` to push it to the test server's websoft9 store. Preflight the `websoft9` container with a <= 10s check and skip the sync when it is absent.
- When `.secrets/remote.env` exists, prefer remote-first for all runtime, deployment, debugging, and validation work; do not default to local container execution unless the user explicitly asks for local reproduction.
- When changing `skills/commands.manifest.json`, command adapter templates, or skill-command mappings, run `make build-ai-commands` and include generated updates under `.opencode/command/`, `.github/prompts/`, and `.codex/prompts/` in the same change.

## Delivery Model

- Issue is the work unit.
- AI does research, implementation, and routine validation.
- Owner only decides demand and final E2E result.
- Use the quality gates in `docs/ai-sdlc/05-quality-gates.md`.

## Main Paths

- Apps: `apps/`
- App metadata: `metadata/maintenance.yaml`, `metadata/archive.yaml`
- Shared skills: `skills/`
- Template: `metadata/templates/`
- Scripts: `ci/scripts/`
- Process docs: `docs/ai-sdlc/`
- CI: `.github/workflows/`

## Testing

- For app-only migration batches, run the focused package gates and runtime checks in `docs/app-package-redesign-spec.md` §9; do not repeat `make test` for every batch. Run `make test` for shared contracts or tooling changes, and before delivery when equivalent PR CI is unavailable. Suites live in `cli/tests`, `tests/build`, `tests/skills`.
- Test contract: `docs/test.md`
- Manual walkthrough: `docs/runbook.md`

## When Updating Apps

- Check upstream version and release notes first.
- Classify the candidate using `docs/ai-sdlc/02-maintenance-policy.md`.
- Update only what is required for the target version.
- Produce a short test report using `docs/ai-sdlc/06-test-report-format.md`.
