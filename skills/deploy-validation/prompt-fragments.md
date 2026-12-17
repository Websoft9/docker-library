# Prompt Fragments

## Access Rule

Missing access blocks the gate; `not_declared` is a failure, not validation evidence. Empty entries require confirmed no network entry.

Follow the V3 access section of `docs/app-package-redesign-spec.md` and run `libs app-check --app <app> --gate access`; retain `access_metadata` warnings. Ports/expose evidence is static only; internal-scope optional ports need `public: false`, no domain/HTTPS, no Compose `ports`/`expose` change, and require upstream or runtime listener verification. Validate real service listeners, protocols and paths for runnable changes; declaration-only edits require metadata evidence, not a fabricated deploy/open/domain result.

## Remote Rule

Follow the validation modes in `SKILL.md`. Direct `app-deploy` runs the package's default Compose inputs, not a rendered V3 instance. A separate deployment directory is not proof of Docker resource isolation. `appstore-sync` is not part of generic deploy-validation.

The remote execution defaults come from `.secrets/remote.env` when the file exists; otherwise the workflow falls back to local execution. The SSH secret lives at `.secrets/ssh/default.pem` under the repository root (git-ignored, chmod 600) unless `--ssh-secret-path` overrides it. Detect the file type before connecting:
- private key file -> use `ssh -i <path>`
- password file -> use a password-capable SSH invocation from the environment

Always pass the dedicated-ephemeral-server connection options: `-o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=15`. The test server's public IP may be reimaged, so a stale `~/.ssh/known_hosts` entry must never block automation; never read or write the shared known_hosts.

Never mix test-server secrets with developer `~/.ssh` keys and never commit them. Fresh direct Compose validation requires a dedicated disposable remote host; local direct mode ignores `--deploy-root`. Probe on the server via localhost by preference.

## Evidence Rule

Every result must carry evidence: gate JSON output, `docker compose` output, probe result, and the relevant log lines. Environment blocks (registry unreachable, no docker daemon) are stated as environment blocks, not app defects.

Database declarations follow `docs/app-database-connection-spec.md`. Include `database_metadata` evidence; the `database` lifecycle check is advisory and does not prove connectivity. For declaration-only changes, report runtime deploy/functional checks as not required and never manufacture that evidence.

## Cleanup Rule

Isolated smoke handles its own cleanup. Direct Compose `--down` deletes project volumes: use it only for the confirmed disposable project owned by this run, even after a failed deployment attempt. Do not deploy or clean up an existing instance when only checking it. Report uncertain ownership as blocked; server deletion stays manual.
