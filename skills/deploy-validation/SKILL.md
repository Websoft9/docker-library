---
name: deploy-validation
description: Use when an app package has been created or changed and must be proven deployable. Runs structure/policy gates, docker compose deploy, reachability, and log checks, and returns validation evidence. Trigger phrases: run validation, deploy check, validate deployment, 部署验证, 验证应用.
---

# Deploy Validation

Prove one app package deploys correctly. Shared by the `new-app`, `app-update`, and `restore-app` workflows.

This skill follows `docs/ai-sdlc/05-quality-gates.md` and `docs/ai-sdlc/06-test-report-format.md`.

Supporting files in this skill:

- `checklist.md`
- `prompt-fragments.md`
- `report-template.md`

## Inputs

Access declarations are required. Missing access blocks validation even though its status is `not_declared`. Do not describe a package as migrated or ready until it has verified entries or an explicitly justified empty array.

Access follows `docs/app-access-spec.md`: inspect `access_metadata` or run `libs app-check --app <app> --gate access`. `matched` only proves static target-service TCP/UDP ports/expose evidence; missing access is unknown, and `unverified` warnings must remain visible. For changed runtime listeners/protocols/paths, test the actual service and endpoint on the deployed instance. Do not equate metadata checks or appstore dictionary sync with a working open action, domain binding or proxy support. Declaration-only edits require static evidence, not deployment claims.

Database declarations follow `docs/app-database-connection-spec.md`. The `database_metadata` result in `app-check` validates declarations and blocks the overall gate on errors; the existing `database` gate checks lifecycle, not connectivity. The `secrets` result in `app-check` validates `env.secrets` declarations against `metadata/secret-rules.json`. A valid declaration does not prove credentials or a live connection. For declaration-only changes without runtime input changes, run metadata checks and explicitly report runtime deployment as not required, rather than claiming deploy/functional evidence.

For secret runtime changes, follow `docs/app-secret-spec.md`: verify Websoft9 supports object declarations and the selected generators, then check formats, shared references, an authenticated application action, retry reuse, and retained keys/data across recreation using disposable instances. Neither `app-deploy` nor dictionary synchronization alone proves that the consumer generated keys. Never print real keys, rotate existing instances, or claim runtime success from template gates alone.

- app name (required)
- target: local | remote (default from `.secrets/remote.env`; fallback local)
- ssh host (required when target=remote)
- ssh user (optional when target=remote; defaults to `root`)
- deploy root (default `/opt/websoft9-test/apps`; the app target is `<deploy_root>/<app>`)
- ssh secret path (default `.secrets/ssh/default.pem` under the repository root; git-ignored, chmod 600; never commit it)

## Steps

For standalone smoke validation of a migration batch on a dedicated local Docker host, use `libs app-tests --isolated --app <app> [--app <app> ...] --json`. It starts and cleans up temporary projects. For app-specific functional cases or remote deployments, use the deployed-instance steps below.

1. Run the gates locally: `make --no-print-directory libs ARGS="app-check --app <app> --json"`. For service-centric migration batches use `libs app-check --batch [--app <app> ...] --json` to check the original and rendered Compose. Stop on failure and report the blocking error.
2. Preflight quickly: probe registry/docs URLs with a 2s per-attempt budget and at most 2 retries; if local egress fails, fetch through the remote host. `libs app-deploy` checks published ports and auto-selects a free 9000-9999 port on conflict, returning `port_overrides` and `base_url`.
3. Run `make --no-print-directory libs ARGS="app-deploy --app <app> [--target <local|remote>] [--ssh-host <ip> --ssh-user <name> --ssh-secret-path <path> --deploy-root <dir>] --json"` to perform the compose deployment primitive. It handles local vs remote resolution, sync, network creation, `config`, `up -d`, and `ps` evidence.
4. Run `make --no-print-directory libs ARGS="app-tests --app <app> [--base-url <url>] [--ssh-host <ip> --ssh-user <name> --ssh-secret-path <path> --deploy-root <dir>] --json"` to perform functional checks. Pass the `base_url` returned by `app-deploy` when it auto-selected an alternate port. When `tests/cases.yml` is absent, the command still runs the default required checks; report the absence as an app-local test gap when the app's core path needs an app-specific check.
5. Check container logs for blocking errors.
6. Cleanup in all outcomes with `make --no-print-directory libs ARGS="app-deploy --app <app> [--target <local|remote>] [--ssh-host <ip> --ssh-user <name> --ssh-secret-path <path> --deploy-root <dir>] --down --json"`. For remote, the server itself stays running; deletion stays manual.
7. Return validation evidence: gates, deploy, functional checks, logs, cleanup, and the server identity when remote.

## Output

- target and server identity (remote only)
- structure gate result
- policy gate result
- deploy result
- functional check result
- log check result
- cleanup status
- first blocking error (when failed)

## Rules

- Validation only; never modify app files.
- Never skip a failed gate; report the first blocking error.
- When the ssh user is not provided, default to `root`. If SSH auth fails with the default user, stop and ask the user for the correct user and secret path; do not retry with guessed users.
- The server is assumed dedicated and ephemeral; its IP is public information and is recorded openly in the report.
- Environment limitations (e.g. registry unreachable, missing docker daemon) are reported as environment blocks, not app defects.
- `down -v` runs even when validation fails; server deletion stays manual.
- Produce evidence in the same language the user used unless the user asks otherwise.
