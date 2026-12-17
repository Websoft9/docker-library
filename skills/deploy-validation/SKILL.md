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

Access follows the V3 access section of `docs/app-package-redesign-spec.md`: inspect `access_metadata` or run `libs app-check --app <app> --gate access`. `matched` only proves static target-service TCP/UDP ports/expose evidence; keep `unverified` warnings visible. Internal-scope optional ports use `public: false` without domain/HTTPS and do not require Compose `ports`/`expose` evidence; verify their declared listeners against upstream documentation or runtime evidence. For changed runtime listeners/protocols/paths, test the actual service and endpoint on the deployed instance. Do not equate metadata checks or appstore dictionary sync with a working open action, domain binding or proxy support. Declaration-only edits require static evidence, not deployment claims.

Validate V3 database providers and bindings with `app-check --gate database-metadata`, and service-level `secrets[]` with `app-check --gate secrets`. The `database` gate checks lifecycle, not connectivity. Valid declarations do not prove credentials or a live connection. For declaration-only changes without runtime input changes, run metadata checks and explicitly report runtime deployment as not required.

For secret runtime changes, follow `docs/app-secret-spec.md`: verify Websoft9 supports object declarations and the selected generators, then check formats, shared references, an authenticated application action, retry reuse, and retained keys/data across recreation using disposable instances. Neither `app-deploy` nor dictionary synchronization alone proves that the consumer generated keys. Never print real keys, rotate existing instances, or claim runtime success from template gates alone.

- app name (required)
- For an update candidate: selected version, expected image references by service, and required validation checks from the caller.
- target: local | remote (default from `.secrets/remote.env`; fallback local)
- ssh host (required when target=remote)
- ssh user (optional when target=remote; defaults to `root`)
- deploy root (default `/opt/websoft9-test/apps`; the app target is `<deploy_root>/<app>`)
- ssh secret path (default `.secrets/ssh/default.pem` under the repository root; git-ignored, chmod 600; never commit it)

## Steps

Choose the validation mode before running any deployment:

- For rendered V3 smoke validation on a dedicated current Docker host, use `libs app-tests --isolated --app <app> [--app <app> ...] --json`. It manages its own temporary project and volumes. It does not support SSH targets, version selection, or app-specific functional cases. Do not override a remote-first requirement to use it.
- For an explicit edition or version, deploy a disposable named instance with `libs app-deploy --app <app> --instance-id <id> --version <version>` and add `--dist <distribution>` for a distribution index. Run `libs app-tests --app <app> --instance-id <id>` with the same target, deploy root and SSH options. Remote named-instance testing rejects a missing or mismatched package revision; use the original checkout or deploy a new disposable instance rather than overriding the saved revision.
- For functional validation of a fresh default package, use the direct Compose steps below only on a dedicated disposable remote host. Local direct mode ignores `--deploy-root` and uses the repository app directory. Allocate a fresh remote deploy root and verify the target directory, effective Compose project, and its containers, networks and volumes do not already exist. Reject fixed or external resources that could be shared, including bind mounts outside the fresh deployment directory. A unique directory alone does not isolate Docker resources. If isolation cannot be established, report runtime validation as blocked.
- For an explicitly selected existing deployment, run only `libs app-tests` against that deployment with the confirmed target and URL. Do not sync, deploy or clean it up. Its results do not prove that the current package revision can be installed.

Direct Compose validation tests the package's default Compose inputs, not a selected V3 edition or a platform-rendered instance. If a different edition or rendered remote instance is required, use an explicitly verified disposable setup or report that scope as not verified; do not silently substitute direct Compose.

For a selected candidate, verify that the planned mode can exercise its expected images and required checks before deployment. `package_images` and a requested `--version` are planning inputs, not runtime evidence. Before crediting functional results, compare the actual container images by service in the same Compose project; use read-only evidence scoped to that project if the deployment output is insufficient. If the image differs or cannot be confirmed, report the mismatch or missing evidence and leave candidate runtime validation unverified. An isolated smoke result alone does not verify a candidate when it cannot establish this evidence.

1. Run the gates locally: `make --no-print-directory libs ARGS="app-check --app <app> --json"`. For service-centric migration batches use `libs app-check --batch [--app <app> ...] --json` to check the original and rendered Compose. Stop on failure and report the blocking error.
2. Preflight quickly: probe registry/docs URLs with a 2s per-attempt budget and at most 2 retries; if local egress fails, fetch through the remote host. `libs app-deploy` checks published ports and auto-selects a free 9000-9999 port on conflict, returning `port_overrides` and `base_url`.
3. For the fresh direct Compose mode only, run `libs app-deploy --app <app> --target remote --deploy-root <fresh-dir> --json` with the verified SSH options. It syncs the package, prepares the network, runs `config` and `up -d`, and returns `ps` evidence.
4. Run `libs app-tests --app <app> --target remote --deploy-root <fresh-dir> --json` with the same SSH options and pass the returned `base_url` with `--base-url` when available. When `tests/cases.yml` is absent, the command still runs the default required checks; report the absence as an app-local test gap when the app's core path needs an app-specific check.
5. Check container logs for blocking errors.
6. After a deployment attempt, clean up only the confirmed disposable direct Compose project, using the same app, target and deploy root: `libs app-deploy --app <app> --target remote --deploy-root <fresh-dir> --down --json`. Reuse the same SSH options. Direct `--down` deletes project volumes. If ownership cannot be confirmed, do not run it; report cleanup as blocked. Never run cleanup for an existing deployment or after a preflight-only failure.
7. Return validation evidence: mode, effective version/images, gates, deploy, functional checks, logs, cleanup, and the server identity when remote. Distinguish not verified from failed.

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
- Verify the host is dedicated and disposable before using direct Compose for fresh functional validation; do not infer this from remote configuration.
- Environment limitations (e.g. registry unreachable, missing docker daemon) are reported as environment blocks, not app defects.
- Destructive cleanup is restricted to the confirmed disposable project owned by this run; server deletion stays manual.
- Produce evidence in the same language the user used unless the user asks otherwise.
